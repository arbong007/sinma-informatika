# SINMA — Sistem Informasi Nilai Mahasiswa

Aplikasi Flask untuk pengelolaan nilai Program Studi Teknik Informatika: dashboard admin, input manual, import/export Excel, portal mahasiswa, dan verifikasi email OTP.

## 1. Persiapan
- Python 3.10 atau lebih baru
- Akun email pengirim. Untuk Gmail, gunakan **App Password**, bukan password akun utama.
- Salin `.env.example` menjadi `.env`, lalu isi semua konfigurasi. Buat SECRET_KEY acak yang panjang dan password admin yang kuat.

## 2. Instalasi lokal (Windows PowerShell)
```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```
Edit `.env`, lalu jalankan:
```powershell
python app.py
```
Buka http://127.0.0.1:5000

## 3. Login admin
Alamat: http://127.0.0.1:5000/admin/login  
Username/password diambil dari `ADMIN_USERNAME` dan `ADMIN_PASSWORD` saat database pertama kali dibuat. Ubah sebelum pemakaian. Jika database sudah pernah dibuat, ubah password melalui pengelolaan database atau tambahkan fitur reset password yang terkontrol.

## 4. Urutan konfigurasi data
1. Login admin.
2. Buat semester.
3. Tambahkan mata kuliah.
4. Tambahkan mahasiswa beserta email yang benar.
5. Input nilai manual atau unduh template Excel, isi, lalu import.
6. Mahasiswa membuka halaman utama, memasukkan NIM dan email terdaftar, lalu memasukkan OTP.

## 5. Format Excel
Header wajib: `nim`, `kode_mk`, `semester`, `nilai`. Kolom opsional: `dosen`. Nilai berada pada rentang 0–100. Kode mata kuliah dan nama semester harus cocok dengan data master.

## 6. Konfigurasi Gmail
- Aktifkan verifikasi 2 langkah pada akun Google pengirim.
- Buat App Password dari pengaturan keamanan Google.
- Isi `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_USERNAME`, `SMTP_PASSWORD`, dan `MAIL_FROM`.
- Jangan memasukkan password utama Gmail.
- Jangan commit file `.env` ke Git atau membagikannya.

## 7. Catatan keamanan sebelum produksi
- Gunakan HTTPS dan reverse proxy.
- Gunakan PostgreSQL, backup terjadwal, dan batasi akses server.
- Atur `SESSION_COOKIE_SECURE=True` di konfigurasi produksi setelah HTTPS aktif.
- Simpan secret dan kredensial SMTP pada environment variable/secret manager.
- Tambahkan MFA admin, reset password, otorisasi peran, audit perubahan nilai (siapa, kapan, nilai lama/baru), serta persetujuan publikasi nilai.
- Tambahkan pembatasan permintaan OTP berdasarkan IP dan NIM menggunakan Redis/rate limiter pada deployment produksi.
- Jangan gunakan data contoh untuk data akademik resmi.
- Kebijakan konversi nilai huruf pada kode merupakan contoh dan wajib disesuaikan dengan aturan akademik resmi program studi/institusi.
- Perhitungan IPS di contoh ini menggunakan konversi sederhana dari nilai angka ke skala 4; sesuaikan dengan tabel konversi resmi sebelum digunakan secara akademik.
- Periksa ketentuan perlindungan data pribadi dan kebijakan retensi data institusi.

## Struktur
```
sinma_flask/
  app.py
  requirements.txt
  .env.example
  README.md
  templates/
```
