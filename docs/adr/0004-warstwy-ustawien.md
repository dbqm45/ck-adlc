# ADR-0004: Trzy warstwy ustawień

Stan: przyjęte, 17 gru 2026.

## Kontekst

`tf` ma sześć warstw ustawień i klasy kluczy. Na start ck-adlc potrzebuje prostoty, ale z możliwością dołożenia warstwy organizacji.

## Decyzja

Warstwy: rdzeń (`defaults.json` pakietu i modułów) → projekt (`adlc.config.json`) → osoba (`~/.ck-adlc/config.json`, potem `.ck-adlc/me.json`). Scalanie: obiekty głęboko, wartości proste i listy zastępowane; listy `narrow` tylko się zwężają; projekt blokuje klucze listą `locked`; klucze `fixed` w rdzeniu (minimum bezpieczeństwa) nie mają wyłącznika. Format JSON.

## Konsekwencje

- ~~Warstwa organizacji dojdzie jako moduł `type: org`~~: zmienione przez [ADR-0006](0006-warstwa-organizacji.md) (warstwa organizacji w rdzeniu, wskazywana przez `extends`).
- `ck config` pokazuje wartość końcową i warstwę źródłową; naruszenie blokady to kod `1` w `ck info`.
- Kod scalania przechodzi z `tf` `packs.py` z testami (`test_config_layers.py`).
