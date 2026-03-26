# QGIS Plugin: Harits Skeletonizer

Plugin ini membungkus algoritma dari `skeletonizer_final.py` menjadi plugin QGIS standar.

## Folder Plugin

Folder plugin ada di:

- `skeletonizer_qgis`

## Cara Instal

1. Tutup QGIS jika sedang terbuka.
2. Copy folder `skeletonizer_qgis` ke folder plugin QGIS user, biasanya:
   - Windows: `%APPDATA%\\QGIS\\QGIS3\\profiles\\default\\python\\plugins\\`
3. Buka QGIS.
4. Aktifkan plugin lewat `Plugins > Manage and Install Plugins`.

## Dependensi

Plugin ini memakai:

- `numpy`
- `shapely`

Jika Python environment QGIS Anda belum punya paket tersebut, install dulu di environment Python QGIS.

## Cara Pakai

1. Tambahkan layer polygon ke QGIS.
2. Jalankan plugin dari:
   - `Plugins > Harits Skeletonizer > Harits Skeletonizer`, atau
   - `Vector > Harits Skeletonizer > Harits Skeletonizer`
3. Pilih layer input polygon.
4. Tentukan file output (`.gpkg`, `.shp`, atau `.geojson`).
5. Atur `Step distance`, `Simplify tolerance`, dan batas waktu per feature bila perlu.
6. Jalankan proses.

## Catatan Implementasi

- Logika skeleton diambil dari `skeletonizer_final.py`.
- `multiprocessing` dan `os._exit()` tidak dibawa langsung ke plugin karena tidak aman untuk sesi QGIS yang sedang berjalan.
- Versi plugin ini memakai pemrosesan in-process yang lebih aman, dengan timeout per feature dan progress dialog.
