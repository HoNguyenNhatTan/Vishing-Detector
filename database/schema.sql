-- =========================================================================
-- schema.sql – Cơ sở dữ liệu VishGuard (MySQL 8 / MariaDB 10.4+ của XAMPP)
-- Chạy:  C:\xampp\mysql\bin\mysql.exe -u root < database\schema.sql
-- ⚠ File này XÓA và tạo lại các bảng -> mất dữ liệu cũ. Chỉ chạy khi cài mới.
-- Thời gian lưu theo giờ Việt Nam (+07:00); PHP đặt time_zone cho mỗi kết nối.
-- =========================================================================

CREATE DATABASE IF NOT EXISTS vishing_detector
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE vishing_detector;

SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS audit_logs;
DROP TABLE IF EXISTS alerts;
DROP TABLE IF EXISTS call_segments;
DROP TABLE IF EXISTS calls;
DROP TABLE IF EXISTS scam_patterns;
DROP TABLE IF EXISTS attacker_profiles;
DROP TABLE IF EXISTS users;
SET FOREIGN_KEY_CHECKS = 1;

-- 1. Người dùng: admin / nhân viên (agent)
CREATE TABLE users (
  id             INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  username       VARCHAR(50)  NOT NULL,
  password_hash  VARCHAR(255) NOT NULL,                  -- password_hash() của PHP
  full_name      VARCHAR(100) NOT NULL,
  role           ENUM('admin','agent') NOT NULL DEFAULT 'agent',
  is_active      TINYINT(1) NOT NULL DEFAULT 1,
  failed_logins  TINYINT UNSIGNED NOT NULL DEFAULT 0,    -- đếm số lần sai mật khẩu liên tiếp
  locked_until   DATETIME NULL,                          -- khóa tạm khi sai quá nhiều
  last_login_at  DATETIME NULL,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_users_username (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 2. Hồ sơ số gọi đến nghi vấn: KHÔNG lưu số thật, chỉ HMAC + số đã che
CREATE TABLE attacker_profiles (
  id              INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  phone_hash      CHAR(64) NOT NULL,                     -- HMAC-SHA256(số chuẩn hóa, pepper bí mật)
  phone_masked    VARCHAR(20) NOT NULL,                  -- ví dụ 091****678
  total_calls     INT UNSIGNED NOT NULL DEFAULT 0,
  high_risk_calls INT UNSIGNED NOT NULL DEFAULT 0,
  max_score       TINYINT UNSIGNED NOT NULL DEFAULT 0,
  first_seen_at   DATETIME NOT NULL,
  last_seen_at    DATETIME NOT NULL,
  notes           VARCHAR(500) NULL,
  UNIQUE KEY uq_ap_phone_hash (phone_hash),
  INDEX idx_ap_last_seen (last_seen_at),
  INDEX idx_ap_high (high_risk_calls)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 3. Mẫu kịch bản lừa đảo (đồng bộ với web/assets/data/scam_patterns.json)
CREATE TABLE scam_patterns (
  id          INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  code        VARCHAR(50) NOT NULL,                      -- ví dụ CREDENTIAL_OTP
  name        VARCHAR(150) NOT NULL,
  category    ENUM('impersonation','urgency','credential','money_transfer',
                   'remote_access','threat','lure','benign') NOT NULL,
  keywords    JSON NOT NULL,                             -- ["mã otp","mật khẩu",...]
  weight      TINYINT NOT NULL DEFAULT 10,               -- âm = giảm điểm (nhóm benign)
  description VARCHAR(500) NULL,
  advice      VARCHAR(500) NULL,                         -- gợi ý xử lý cho nhân viên
  is_active   TINYINT(1) NOT NULL DEFAULT 1,
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_sp_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 4. Cuộc gọi
CREATE TABLE calls (
  id                  BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  call_uuid           CHAR(36) NOT NULL,                 -- trình duyệt sinh -> lưu nhiều lần không trùng
  agent_id            INT UNSIGNED NOT NULL,
  attacker_profile_id INT UNSIGNED NULL,
  source              ENUM('mic','file','voip') NOT NULL DEFAULT 'mic',
  started_at          DATETIME NOT NULL,
  ended_at            DATETIME NULL,
  duration_sec        INT UNSIGNED NOT NULL DEFAULT 0,
  final_score         TINYINT UNSIGNED NOT NULL DEFAULT 0,
  risk_level          ENUM('low','medium','high') NOT NULL DEFAULT 'low',
  analysis_mode       ENUM('rules','ai') NOT NULL DEFAULT 'rules',   -- 'ai' = có kết quả từ Python
  synthetic_suspected TINYINT(1) NOT NULL DEFAULT 0,
  consent_notified    TINYINT(1) NOT NULL DEFAULT 0,      -- đã thông báo ghi âm/phân tích
  agent_verdict       ENUM('unknown','scam','legit') NOT NULL DEFAULT 'unknown',  -- nhân viên xác nhận
  created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_calls_uuid (call_uuid),
  CONSTRAINT chk_calls_score CHECK (final_score <= 100),
  CONSTRAINT fk_calls_agent    FOREIGN KEY (agent_id) REFERENCES users(id) ON DELETE RESTRICT,
  CONSTRAINT fk_calls_attacker FOREIGN KEY (attacker_profile_id)
             REFERENCES attacker_profiles(id) ON DELETE SET NULL,
  INDEX idx_calls_started       (started_at),
  INDEX idx_calls_level_started (risk_level, started_at),
  INDEX idx_calls_agent_started (agent_id, started_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 5. Đoạn 3–5 giây của cuộc gọi
CREATE TABLE call_segments (
  id                     BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  call_id                BIGINT UNSIGNED NOT NULL,
  seq_no                 INT UNSIGNED NOT NULL,
  start_ms               INT UNSIGNED NOT NULL,
  end_ms                 INT UNSIGNED NOT NULL,
  transcript_masked      TEXT NULL,                       -- đã che SĐT, số thẻ, CCCD, OTP
  text_source            ENUM('webspeech','whisper','manual') NOT NULL,
  rule_score             TINYINT UNSIGNED NOT NULL DEFAULT 0,
  text_score             TINYINT UNSIGNED NULL,           -- NULL khi Python không chạy
  audio_score            TINYINT UNSIGNED NULL,
  final_score            TINYINT UNSIGNED NOT NULL,
  risk_level             ENUM('low','medium','high') NOT NULL,
  is_synthetic_suspected TINYINT(1) NOT NULL DEFAULT 0,
  reasons                JSON NULL,
  created_at             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_segment (call_id, seq_no),
  CONSTRAINT chk_seg_score CHECK (final_score <= 100 AND rule_score <= 100),
  CONSTRAINT fk_seg_call FOREIGN KEY (call_id) REFERENCES calls(id) ON DELETE CASCADE,
  INDEX idx_seg_level_created (risk_level, created_at),
  INDEX idx_seg_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 6. Cảnh báo (nhân viên xử lý: đã xem / xác nhận / báo nhầm)
CREATE TABLE alerts (
  id          BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  call_id     BIGINT UNSIGNED NOT NULL,
  segment_id  BIGINT UNSIGNED NULL,
  pattern_id  INT UNSIGNED NULL,
  level       ENUM('low','medium','high') NOT NULL,
  score       TINYINT UNSIGNED NOT NULL,
  source      ENUM('rules','ai') NOT NULL,
  message     VARCHAR(255) NOT NULL,
  status      ENUM('open','acknowledged','confirmed','false_positive') NOT NULL DEFAULT 'open',
  handled_by  INT UNSIGNED NULL,
  handled_at  DATETIME NULL,
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_alert_call    FOREIGN KEY (call_id)    REFERENCES calls(id)         ON DELETE CASCADE,
  CONSTRAINT fk_alert_segment FOREIGN KEY (segment_id) REFERENCES call_segments(id) ON DELETE SET NULL,
  CONSTRAINT fk_alert_pattern FOREIGN KEY (pattern_id) REFERENCES scam_patterns(id) ON DELETE SET NULL,
  CONSTRAINT fk_alert_user    FOREIGN KEY (handled_by) REFERENCES users(id)         ON DELETE SET NULL,
  INDEX idx_alert_created       (created_at),
  INDEX idx_alert_level_created (level, created_at),
  INDEX idx_alert_status        (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 7. Nhật ký kiểm toán
CREATE TABLE audit_logs (
  id          BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id     INT UNSIGNED NULL,
  action      VARCHAR(50) NOT NULL,      -- login_ok, login_fail, logout, token_issued, call_saved, alert_update…
  target_type VARCHAR(30) NULL,
  target_id   BIGINT UNSIGNED NULL,
  ip_address  VARCHAR(45) NOT NULL,      -- đủ độ dài cho IPv6
  user_agent  VARCHAR(255) NULL,
  details     JSON NULL,
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_audit_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
  INDEX idx_audit_created        (created_at),
  INDEX idx_audit_user_created   (user_id, created_at),
  INDEX idx_audit_action_created (action, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
