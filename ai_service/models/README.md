# ai_service/models

Thư mục chứa mô hình đã train (không commit lên git vì nặng):

| File/thư mục | Sinh bởi | Ghi chú |
|---|---|---|
| `baseline_tfidf.joblib` | `py scripts\train_baseline.py` | TF-IDF + Logistic Regression, train vài giây trên CPU |
| `phobert-vishing/` | `notebooks/train_text_classifier.ipynb` | PhoBERT fine-tune, nên train trên Google Colab (GPU) rồi chép về |

Không có mô hình nào thì dịch vụ vẫn chạy, chỉ dùng bộ luật từ khóa.
