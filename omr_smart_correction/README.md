# OMR Smart Correction – UPT SMP Negeri 1 Merakurak

Aplikasi web lokal untuk membuat ujian, memasukkan kunci A-D, memindai LJK, mengoreksi, dan mengekspor rekap Excel.

## Menjalankan di Windows
1. Instal Python 3.10 atau lebih baru dari https://www.python.org/downloads/ (centang "Add Python to PATH").
2. Ekstrak ZIP ini.
3. Buka folder `omr_smart_correction`.
4. Klik address bar File Explorer, ketik `cmd`, lalu Enter.
5. Jalankan:
   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   uvicorn app:app --host 0.0.0.0 --port 8000
   ```
6. Buka `http://localhost:8000` di komputer.
7. Untuk HP yang satu Wi-Fi: buka `http://IP-KOMPUTER:8000` (ganti dengan IP lokal komputer).

## Cara menggunakan
1. Buat ujian dan pilih jumlah soal (default 50).
2. Isi seluruh kunci jawaban.
3. Pilih LJK JPG/PNG atau PDF yang sudah diekspor menjadi gambar. Versi awal ini menerima gambar JPG/PNG.
4. Klik proses scan. Satu file = satu lembar LJK.
5. Isi nama/nomor peserta pada hasil scan, lalu ekspor Excel.

## Catatan penting tentang akurasi
- Pembacaan bulatan menggunakan OpenCV dan koordinat template awal yang diperkirakan dari foto LJK yang diberikan.
- Foto contoh yang diberikan memperlihatkan beberapa lembar bertumpuk dan perspektif; itu belum cukup untuk menjamin koordinat bulatan akurat untuk semua hasil foto.
- Karena itu, aplikasi ini adalah versi awal yang bisa dijalankan dan perlu kalibrasi/uji pada satu lembar LJK asli yang dipindai lurus, terang, utuh, dan berisi contoh arsiran.
- Jangan gunakan hasil nilai untuk penilaian resmi sebelum hasil scan dibandingkan manual dan template divalidasi.
- Deteksi nama/nomor peserta otomatis dan PDF multi-halaman belum diaktifkan; identitas dapat diisi pada tabel hasil.
