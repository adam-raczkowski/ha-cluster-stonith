// Sieć: W5500 po SPI bez linii INT, adres statyczny, nadzór i samodzielne odzyskiwanie.
#pragma once

void netBegin();

// Wywoływać w każdej iteracji loop(). Zwraca true, gdy W5500 był resetowany
// i inicjalizowany ponownie (serwer HTTP powinien otworzyć gniazdo od nowa).
bool netLoop();

bool netLinkUp();
