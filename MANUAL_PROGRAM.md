# Manual Program Automated Item Reviewer

## 1. Pendahuluan

Automated Item Reviewer adalah aplikasi yang dirancang untuk membantu proses evaluasi kualitas soal Sekolah Dasar. Program ini menilai kesesuaian antara butir soal, kunci jawaban, dan materi acuan. Sistem menggunakan pendekatan Natural Language Processing dengan SBERT dan mT5.

## 2. Kebutuhan Sistem

Perangkat yang dibutuhkan:

- Laptop atau komputer.
- Python 3.10 atau versi yang lebih baru.
- Visual Studio Code atau editor sejenis.
- Koneksi internet pada saat instalasi library dan pengunduhan model pertama kali.

Library utama yang digunakan:

- fastapi
- uvicorn
- pandas
- openpyxl
- numpy
- scikit-learn
- sentence-transformers
- transformers
- evaluate
- rouge-score
- torch
- pypdf
- pdfplumber
- reportlab

## 3. Cara Instalasi

1. Download atau clone repository dari GitHub.
2. Buka folder project menggunakan Visual Studio Code.
3. Buka terminal pada folder project.
4. Jalankan perintah berikut untuk membuat virtual environment:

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

6. Install seluruh library dengan perintah:

```bash
pip install -r requirements.txt
```

## 4. Cara Menjalankan Program

Jalankan backend dengan perintah:

```bash
uvicorn backend.app:app --reload --host 0.0.0.0 --port 8000
```

Setelah perintah berhasil dijalankan, buka browser dan akses alamat berikut:

```text
http://localhost:8000
```

## 5. Cara Menggunakan Program

### 5.1 Evaluasi Satu Soal

1. Pilih mata pelajaran.
2. Pilih kelas.
3. Masukkan butir soal.
4. Masukkan kunci jawaban.
5. Pilih pendekatan evaluasi.
6. Klik tombol evaluasi.
7. Sistem menampilkan skor, status, analisis, dan rekomendasi.

### 5.2 Perbandingan Pendekatan

1. Masukkan data soal dan jawaban.
2. Pilih fitur perbandingan.
3. Sistem menjalankan pendekatan SBERT + mT5 dan mT5 langsung.
4. Hasil dari kedua pendekatan ditampilkan untuk dibandingkan.

### 5.3 Upload File Soal

1. Siapkan file soal sesuai format yang didukung.
2. Upload file melalui halaman aplikasi.
3. Sistem membaca data soal dan jawaban.
4. Sistem menampilkan hasil evaluasi untuk setiap butir soal.

### 5.4 Export Hasil

Hasil evaluasi dapat diekspor ke format CSV, XLSX, atau PDF melalui tombol export yang tersedia pada aplikasi.

## 6. Output Program

Output utama program meliputi:

- Skor akhir evaluasi.
- Status soal, yaitu Relevan, Direvisi, atau Tidak Relevan.
- Analisis singkat.
- Rekomendasi perbaikan soal.
- Potongan materi acuan yang paling sesuai.
- Nilai ROUGE-1 untuk evaluasi kemiripan teks.

## 7. Penutup

Manual ini digunakan sebagai panduan instalasi dan penggunaan program Automated Item Reviewer. Program ini dapat membantu proses evaluasi awal kualitas soal, tetapi hasil akhir tetap dapat ditinjau kembali oleh guru atau penyusun soal.
