<?php
/**
 * api/save_call.php – Lưu cuộc gọi + các đoạn + tạo cảnh báo.
 *
 * Gọi được NHIỀU LẦN cho cùng call_uuid (trình duyệt lưu mỗi 20 giây và khi
 * kết thúc) -> dùng upsert nên không bị trùng, trình duyệt sập giữa chừng
 * cũng không mất dữ liệu đã lưu.
 * - Che PII ở phía server (phòng thủ nhiều lớp, dù client đã gửi bản đã che).
 * - Số gọi đến: chỉ lưu HMAC + số đã che.
 * - Cảnh báo chỉ tạo khi mức rủi ro của cuộc gọi TĂNG lên (tránh spam).
 */
declare(strict_types=1);

const VD_API = true;
require_once __DIR__ . '/../includes/auth.php';

require_method('POST');
$user = api_require_login();
require_csrf();

$maxTranscript = (int) cfg('limits.max_transcript', 2000);
$maxReasons = (int) cfg('limits.max_reasons', 10);
$body = read_json_body((int) cfg('limits.save_call_max_bytes', 1048576));

/* --------------------------- Kiểm tra cấp cuộc gọi ------------------------ */
$callUuid = $body['call_uuid'] ?? null;
if (!is_valid_uuid($callUuid)) {
    json_error('call_uuid không hợp lệ');
}
$callUuid = strtolower($callUuid);

$source = $body['source'] ?? 'mic';
if (!in_array($source, ['mic', 'file', 'voip'], true)) {
    json_error('source không hợp lệ');
}
if (($body['consent_notified'] ?? false) !== true) {
    json_error('Chưa xác nhận đã thông báo ghi âm cho khách hàng – không lưu dữ liệu.', 422);
}
$startedAt = parse_client_datetime($body['started_at'] ?? null);
if (!$startedAt) {
    json_error('started_at không hợp lệ (cần ISO 8601, ví dụ 2026-12-01T09:30:00+07:00)');
}
$endedAt = null;
if (($body['ended_at'] ?? null) !== null) {
    $endedAt = parse_client_datetime($body['ended_at']);
    if (!$endedAt || $endedAt < $startedAt) {
        json_error('ended_at không hợp lệ');
    }
}
$mode = $body['analysis_mode'] ?? 'rules';
if (!in_array($mode, ['rules', 'ai'], true)) {
    json_error('analysis_mode không hợp lệ');
}
$verdict = $body['agent_verdict'] ?? 'unknown';
if (!in_array($verdict, ['unknown', 'scam', 'legit'], true)) {
    json_error('agent_verdict không hợp lệ');
}
$callerRaw = $body['caller_number'] ?? null;
if ($callerRaw !== null && (!is_string($callerRaw) || strlen($callerRaw) > 20 || !preg_match('/^\+?[0-9 .\-]*$/', $callerRaw))) {
    json_error('caller_number không hợp lệ');
}
$segmentsIn = $body['segments'] ?? [];
if (!is_array($segmentsIn) || !array_is_list($segmentsIn)) {
    json_error('segments phải là một mảng');
}
if (count($segmentsIn) > (int) cfg('limits.max_segments', 720)) {
    json_error('Quá nhiều đoạn trong một lần lưu', 413);
}

/* ------------------------------ Kiểm tra từng đoạn ------------------------ */
$allowedReasonSources = ['rules', 'text', 'audio', 'fusion', 'external', 'meta'];
$segments = [];
foreach ($segmentsIn as $i => $s) {
    if (!is_array($s)) {
        json_error("Đoạn #$i không hợp lệ");
    }
    $seq = int_in_range($s['seq_no'] ?? null, 0, 100000);
    $startMs = int_in_range($s['start_ms'] ?? null, 0, 86400000);
    $endMs = int_in_range($s['end_ms'] ?? null, 0, 86400000);
    $ruleScore = int_in_range($s['rule_score'] ?? 0, 0, 100);
    $finalScore = int_in_range($s['final_score'] ?? null, 0, 100);
    $level = valid_level($s['level'] ?? null);
    $textSource = $s['text_source'] ?? 'manual';

    $textScore = null;
    if (($s['text_score'] ?? null) !== null) {
        $textScore = int_in_range($s['text_score'], 0, 100);
        if ($textScore === null) {
            json_error("Đoạn #$i: text_score không hợp lệ");
        }
    }
    $audioScore = null;
    if (($s['audio_score'] ?? null) !== null) {
        $audioScore = int_in_range($s['audio_score'], 0, 100);
        if ($audioScore === null) {
            json_error("Đoạn #$i: audio_score không hợp lệ");
        }
    }
    if ($seq === null || $startMs === null || $endMs === null || $ruleScore === null || $finalScore === null
        || $level === null || $endMs < $startMs || !in_array($textSource, ['webspeech', 'whisper', 'manual'], true)) {
        json_error("Đoạn #$i: dữ liệu không hợp lệ");
    }

    $transcript = $s['transcript'] ?? '';
    if (!is_string($transcript)) {
        json_error("Đoạn #$i: transcript không hợp lệ");
    }
    $transcript = mask_pii(mb_substr(trim($transcript), 0, $maxTranscript));

    $reasons = [];
    if (isset($s['reasons']) && is_array($s['reasons'])) {
        foreach (array_slice($s['reasons'], 0, $maxReasons) as $r) {
            if (!is_array($r)) {
                continue;
            }
            $code = is_string($r['code'] ?? null) ? strtoupper(substr($r['code'], 0, 50)) : '';
            if (!preg_match('/^[A-Z0-9_]{1,50}$/', $code)) {
                continue;
            }
            $src = in_array($r['source'] ?? '', $allowedReasonSources, true) ? $r['source'] : 'rules';
            $detail = is_string($r['detail'] ?? null) ? mask_pii(mb_substr($r['detail'], 0, 200)) : '';
            $reasons[] = ['code' => $code, 'source' => $src, 'detail' => $detail];
        }
    }

    $segments[$seq] = [
        'seq_no' => $seq,
        'start_ms' => $startMs,
        'end_ms' => $endMs,
        'transcript' => $transcript,
        'text_source' => $textSource,
        'rule_score' => $ruleScore,
        'text_score' => $textScore,
        'audio_score' => $audioScore,
        'final_score' => $finalScore,
        'level' => $level,
        'synthetic' => ($s['is_synthetic_suspected'] ?? false) === true,
        'reasons' => $reasons,
    ];
}
ksort($segments);

/* --------------------------------- Ghi CSDL ------------------------------- */
$pdo = db();
$alertsCreated = 0;
$callerStored = false;
try {
    $pdo->beginTransaction();

    $st = $pdo->prepare('SELECT id, agent_id, risk_level, final_score, duration_sec, attacker_profile_id
                         FROM calls WHERE call_uuid = ? FOR UPDATE');
    $st->execute([$callUuid]);
    $existing = $st->fetch() ?: null;

    if ($existing && (int) $existing['agent_id'] !== $user['id']) {
        $pdo->rollBack();
        json_error('Bạn không có quyền ghi vào cuộc gọi này', 403);
    }

    // Hồ sơ số gọi đến (chỉ HMAC + số đã che)
    $profileId = $existing && $existing['attacker_profile_id'] !== null ? (int) $existing['attacker_profile_id'] : null;
    if ($profileId === null && is_string($callerRaw) && trim($callerRaw) !== '') {
        $norm = normalize_phone($callerRaw);
        if ($norm !== null && secret_is_strong((string) cfg('security.phone_pepper'))) {
            $pdo->prepare(
                'INSERT INTO attacker_profiles (phone_hash, phone_masked, total_calls, first_seen_at, last_seen_at)
                 VALUES (?, ?, 1, NOW(), NOW())
                 ON DUPLICATE KEY UPDATE total_calls = total_calls + 1, last_seen_at = NOW(), id = LAST_INSERT_ID(id)'
            )->execute([hash_phone($norm), mask_phone($norm)]);
            $profileId = (int) $pdo->lastInsertId();
            $callerStored = true;
        }
    }

    // Tổng hợp mức rủi ro cao nhất
    $prevLevel = $existing['risk_level'] ?? 'low';
    $maxScore = (int) ($existing['final_score'] ?? 0);
    $maxLevel = $prevLevel;
    $synthAny = false;
    $maxEndMs = 0;
    foreach ($segments as $seg) {
        $maxScore = max($maxScore, $seg['final_score']);
        if (level_rank($seg['level']) > level_rank($maxLevel)) {
            $maxLevel = $seg['level'];
        }
        $synthAny = $synthAny || $seg['synthetic'];
        $maxEndMs = max($maxEndMs, $seg['end_ms']);
    }
    $duration = $endedAt
        ? max(0, $endedAt->getTimestamp() - $startedAt->getTimestamp())
        : max((int) ($existing['duration_sec'] ?? 0), (int) ceil($maxEndMs / 1000));

    if (!$existing) {
        $pdo->prepare(
            'INSERT INTO calls (call_uuid, agent_id, attacker_profile_id, source, started_at, ended_at, duration_sec,
                                final_score, risk_level, analysis_mode, synthetic_suspected, consent_notified, agent_verdict)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)'
        )->execute([
            $callUuid, $user['id'], $profileId, $source,
            $startedAt->format('Y-m-d H:i:s'), $endedAt?->format('Y-m-d H:i:s'), $duration,
            $maxScore, $maxLevel, $mode, $synthAny ? 1 : 0, $verdict,
        ]);
        $callId = (int) $pdo->lastInsertId();
    } else {
        $callId = (int) $existing['id'];
        $pdo->prepare(
            "UPDATE calls SET ended_at = COALESCE(?, ended_at), duration_sec = ?, final_score = ?, risk_level = ?,
                    analysis_mode = IF(analysis_mode = 'ai', 'ai', ?),
                    synthetic_suspected = GREATEST(synthetic_suspected, ?), agent_verdict = ?,
                    attacker_profile_id = COALESCE(attacker_profile_id, ?)
             WHERE id = ?"
        )->execute([
            $endedAt?->format('Y-m-d H:i:s'), $duration, $maxScore, $maxLevel,
            $mode, $synthAny ? 1 : 0, $verdict, $profileId, $callId,
        ]);
    }

    // Upsert các đoạn
    $segUpsert = $pdo->prepare(
        'INSERT INTO call_segments (call_id, seq_no, start_ms, end_ms, transcript_masked, text_source, rule_score,
                                    text_score, audio_score, final_score, risk_level, is_synthetic_suspected, reasons)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
         ON DUPLICATE KEY UPDATE start_ms = VALUES(start_ms), end_ms = VALUES(end_ms),
            transcript_masked = VALUES(transcript_masked), text_source = VALUES(text_source),
            rule_score = VALUES(rule_score), text_score = VALUES(text_score), audio_score = VALUES(audio_score),
            final_score = VALUES(final_score), risk_level = VALUES(risk_level),
            is_synthetic_suspected = VALUES(is_synthetic_suspected), reasons = VALUES(reasons)'
    );
    $segId = $pdo->prepare('SELECT id FROM call_segments WHERE call_id = ? AND seq_no = ?');

    // Mã mẫu -> id để gắn cảnh báo với kịch bản lừa đảo
    $patternIds = [];
    foreach ($pdo->query('SELECT id, code FROM scam_patterns') as $row) {
        $patternIds[$row['code']] = (int) $row['id'];
    }
    $alertInsert = $pdo->prepare(
        'INSERT INTO alerts (call_id, segment_id, pattern_id, level, score, source, message) VALUES (?, ?, ?, ?, ?, ?, ?)'
    );

    $running = $prevLevel;
    foreach ($segments as $seg) {
        $segUpsert->execute([
            $callId, $seg['seq_no'], $seg['start_ms'], $seg['end_ms'], $seg['transcript'], $seg['text_source'],
            $seg['rule_score'], $seg['text_score'], $seg['audio_score'], $seg['final_score'], $seg['level'],
            $seg['synthetic'] ? 1 : 0,
            json_encode($seg['reasons'], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES),
        ]);

        // Cảnh báo khi mức rủi ro vượt mức cao nhất trước đó
        if ($seg['level'] !== 'low' && level_rank($seg['level']) > level_rank($running)) {
            $segId->execute([$callId, $seg['seq_no']]);
            $sid = (int) $segId->fetchColumn();
            $patternId = null;
            $firstDetail = '';
            foreach ($seg['reasons'] as $r) {
                if ($patternId === null && isset($patternIds[$r['code']])) {
                    $patternId = $patternIds[$r['code']];
                }
                if ($firstDetail === '' && $r['detail'] !== '') {
                    $firstDetail = $r['detail'];
                }
            }
            $message = 'Rủi ro ' . mb_strtolower(level_label($seg['level'])) . ' tại ' . fmt_duration(intdiv($seg['start_ms'], 1000))
                . ($firstDetail !== '' ? ' – ' . $firstDetail : '');
            $alertInsert->execute([
                $callId, $sid ?: null, $patternId, $seg['level'], $seg['final_score'],
                $seg['text_score'] !== null ? 'ai' : 'rules', mb_substr($message, 0, 255),
            ]);
            $alertsCreated++;
            $running = $seg['level'];
        }
    }

    // Cập nhật hồ sơ số gọi đến
    if ($profileId !== null) {
        $becameHigh = $maxLevel === 'high' && $prevLevel !== 'high';
        $pdo->prepare(
            'UPDATE attacker_profiles SET max_score = GREATEST(max_score, ?), last_seen_at = NOW(),
                    high_risk_calls = high_risk_calls + ? WHERE id = ?'
        )->execute([$maxScore, $becameHigh ? 1 : 0, $profileId]);
    }

    $pdo->commit();
} catch (Throwable $e) {
    if ($pdo->inTransaction()) {
        $pdo->rollBack();
    }
    error_log('[VishGuard] save_call lỗi: ' . $e->getMessage());
    json_error('Lỗi khi lưu dữ liệu cuộc gọi', 500);
}

if (!$existing || $endedAt !== null) {
    audit_log($user['id'], $endedAt !== null ? 'call_ended' : 'call_saved', 'call', $callId, [
        'segments' => count($segments),
        'level' => $maxLevel,
        'verdict' => $verdict,
    ]);
}

json_response([
    'ok' => true,
    'call_id' => $callId,
    'segments_saved' => count($segments),
    'alerts_created' => $alertsCreated,
    'risk_level' => $maxLevel,
    'final_score' => $maxScore,
    'caller_stored' => $callerStored,
]);
