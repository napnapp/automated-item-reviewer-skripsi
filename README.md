# Automated Item Reviewer — Program Skripsi

Program ini merupakan aplikasi **Automated Item Reviewer** untuk membantu evaluasi kualitas soal Sekolah Dasar. Sistem menggunakan pendekatan **SBERT + mT5** dan **mT5 langsung** untuk menilai kesesuaian antara soal, kunci jawaban, dan materi acuan.

## Identitas

- Nama: Nafisya Sefa Nur Vinta
- NIM: 535220003
- Universitas: Universitas Tarumanagara
- Tahun: 2026

## Isi Repository

```text
backend/                         Source code backend FastAPI
frontend/                        Tampilan antarmuka aplikasi
data/                            Dataset soal, jawaban, dan materi acuan
hasil_evaluasi_model.json        Hasil evaluasi model
hasil_perbandingan_model.json    Hasil perbandingan pendekatan model
requirements.txt                 Daftar library Python
MANUAL_PROGRAM.md                Panduan instalasi dan penggunaan program
README.md                        Penjelasan repository
```

## Teknologi yang Digunakan

- Python
- FastAPI
- Uvicorn
- Pandas
- Scikit-learn
- Sentence-Transformers/SBERT
- Transformers/mT5
- ROUGE
- HTML, CSS, dan JavaScript

## Cara Instalasi

1. Pastikan Python sudah terpasang. Disarankan menggunakan Python 3.10 atau versi yang lebih baru.
2. Buka folder project di VSCode.
3. Buka terminal pada folder project.
4. Buat virtual environment jika diperlukan:

```bash
python -m venv .venv
```

5. Aktifkan virtual environment.

Windows:

```bash
.venv\Scripts\activate
```

Mac/Linux:

```bash
source .venv/bin/activate
```

6. Install library yang dibutuhkan:

```bash
pip install -r requirements.txt
```

## Cara Menjalankan Program

Jalankan perintah berikut pada terminal:

```bash
uvicorn backend.app:app --reload --host 0.0.0.0 --port 8000
```

Setelah backend berjalan, buka browser dan akses:

```text
http://localhost:8000
```

## Fitur Program

1. Evaluasi satu butir soal berdasarkan mapel, kelas, soal, dan kunci jawaban.
2. Evaluasi menggunakan pendekatan SBERT + mT5.
3. Evaluasi menggunakan pendekatan mT5 langsung.
4. Perbandingan hasil dari dua pendekatan.
5. Upload file soal guru untuk evaluasi banyak soal.
6. Export riwayat evaluasi ke format CSV, XLSX, dan PDF.
7. Evaluasi model menggunakan dataset uji.

## Batas Input

- Butir soal maksimal 1000 karakter.
- Kunci jawaban maksimal 800 karakter.
- Upload maksimal 5 file.
- Setiap file maksimal 500 soal.

## Struktur Backend

- `backend/app.py`: file utama API dan routing aplikasi.
- `backend/data_loader.py`: memuat dataset soal, jawaban, dan materi acuan.
- `backend/evaluator.py`: proses evaluasi soal menggunakan SBERT dan mT5.
- `backend/model_evaluation.py`: proses evaluasi model dan perbandingan pendekatan.
- `backend/upload_parser.py`: membaca file upload dari pengguna.

## Catatan

Pada saat pertama kali dijalankan, program dapat membutuhkan koneksi internet untuk mengunduh model SBERT dan mT5 dari Hugging Face apabila model belum tersedia di perangkat.
