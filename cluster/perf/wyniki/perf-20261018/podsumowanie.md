| Profil | Miara | Lokalny | DRBD | DRBD / lokalny |
|---|---|---|---|---|
| zapis-sekw | przepustowość [MB/s] | 482 | 306 | 0,64 |
| wal-fdatasync | zapisów 8 KiB z fdatasync na sekundę | 968 | 622 | 0,64 |
| wal-fdatasync | fdatasync, mediana [ms] | 0,73 | 1,20 | 1,64 |
| wal-fdatasync | fdatasync, 99. percentyl [ms] | 1,99 | 3,16 | 1,59 |
| zapis-los-4k | IOPS (kolejka 32) | 76795 | 12339 | 0,16 |
| zapis-los-4k | opóźnienie, 99. percentyl [ms] | 0,49 | 3,49 | 7,07 |
| odczyt-los-4k | IOPS (kolejka 32) | 59023 | 63771 | 1,08 |
| odczyt-los-4k | opóźnienie, 99. percentyl [ms] | 0,99 | 0,86 | 0,87 |
