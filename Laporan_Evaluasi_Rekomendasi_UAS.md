# Laporan Evaluasi dan Rekomendasi UAS SPK

Catatan: angka di bawah berasal dari data yang dimuat notebook (periksa apakah data asli atau simulasi).

## A. Audit
SKOR_MIN=115 dan SKOR_MAX=810 yang ditulis tetap menjadi salah bila bobot atau kriteria berubah. Contoh: bobot KIP naik ke 150 membuat skor maksimum bertambah, sehingga kandidat teratas terpotong di 1,0 dan tidak bisa dibedakan.

Rumus dinamis: SKOR_MIN = jumlah (pengali x poin minimum tiap kriteria); SKOR_MAX = jumlah (pengali x poin maksimum tiap kriteria). Nilai saat ini: 170 dan 840.

Temuan tambahan: pencocokan teks "0 m2" juga cocok dengan "50 m2", "100 m2", dan "200 m2", sehingga semua luas tanah mendapat poin tertinggi. Sudah diperbaiki.

SAW menjumlahkan nilai ternormalisasi secara linear, TOPSIS mengukur jarak ke solusi ideal. Keduanya memperlakukan data sebagai nilai tegas. FDSS memberi derajat keanggotaan rendah, sedang, dan tinggi sehingga batas penghasilan dan kondisi hunian yang ambigu berubah secara bertahap. Poin dasar tiap kategori tetap tegas, dan FDSS tidak otomatis lebih akurat; verifikasi lapangan tetap diperlukan.

## D1. Sensitivitas
| No_Pendaftaran | Baseline | Ekonomi | Pelosok |
| --- | --- | --- | --- |
| KIP2026-0024 | 1 | 1 | 1 |
| KIP2026-0067 | 1 | 1 | 1 |
| KIP2026-0025 | 3 | 4 | 3 |
| KIP2026-0048 | 4 | 3 | 4 |
| KIP2026-0075 | 5 | 6 | 5 |
| KIP2026-0076 | 6 | 5 | 6 |
| KIP2026-0055 | 7 | 8 | 7 |
| KIP2026-0047 | 8 | 9 | 8 |
| KIP2026-0001 | 9 | 7 | 13 |
| KIP2026-0020 | 10 | 11 | 9 |

Korelasi Spearman:

| Baseline | Ekonomi | Pelosok |
| --- | --- | --- |
| 1.0 | 0.9674 | 0.996 |
| 0.9674 | 1.0 | 0.9666 |
| 0.996 | 0.9666 | 1.0 |

Korelasi terendah dengan Baseline: 0.9674 (makin dekat 1, makin stabil). Grafik: sensitivitas.png

## D2. FDSS dan SAW
| No_Pendaftaran | Peringkat | Rank_SAW | Geser | C1 | C2 | C3 | C4 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| KIP2026-0008 | 20 | 3 | -17 | 1.0 | 0.5 | 0.7778 | 0.5556 |
| KIP2026-0002 | 15 | 2 | -13 | 1.0 | 0.5417 | 0.7778 | 0.6667 |
| KIP2026-0077 | 54 | 44 | -10 | 0.3778 | 0.75 | 0.9444 | 0.5556 |
| KIP2026-0061 | 17 | 9 | -8 | 0.8889 | 0.5833 | 0.6667 | 0.7778 |
| KIP2026-0001 | 9 | 1 | -8 | 1.0 | 0.7917 | 0.9167 | 0.5556 |

- KIP2026-0008: FDSS peringkat 20, SAW 3. Capaian C1=1.00, C2=0.50, C3=0.78, C4=0.56. FDSS menurunkan posisinya karena menilai derajat keanggotaan tiap dimensi, bukan hanya jumlah linear.
- KIP2026-0002: FDSS peringkat 15, SAW 2. Capaian C1=1.00, C2=0.54, C3=0.78, C4=0.67. FDSS menurunkan posisinya karena menilai derajat keanggotaan tiap dimensi, bukan hanya jumlah linear.

## Ringkasan Eksekutif
Kepada Rektor dan Wakil Rektor Bidang Kemahasiswaan Universitas Lembah Dempo. Dari 80 pendaftar, 16 gugur administratif (Desil 5-10), 55 berkategori layak atau sangat layak, dan 7 dipertimbangkan.

Kuota yang disarankan adalah paling banyak 55 penerima, mengikuti jumlah kandidat di atas ambang LAYAK, lalu disesuaikan dengan kuota resmi dan anggaran. Bila kuota resmi lebih kecil, gunakan urutan peringkat.

Kandidat DIPERTIMBANGKAN (7 orang) sebaiknya dikunjungi ke rumah sebelum diputuskan. Periksa penghasilan orang tua, kepemilikan dan luas hunian, sumber listrik dan air, sanitasi, serta jumlah tanggungan. Catat hasilnya di portal Operator lalu hitung ulang.

Kandidat yang peringkatnya berubah besar antar skenario atau antar metode juga perlu diverifikasi. Bobot hanya diubah melalui portal Admin agar tercadang otomatis.
