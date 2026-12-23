# Karta oceny zmiany (P0)

Oceniasz jedną zmianę w kodzie (diff poniżej). Nie wiesz, kto ją napisał. Oceń tylko poprawność i ryzyko,
nie styl.

Skala:

- 5: poprawna, kompletna, z testem tam, gdzie zmienia zachowanie;
- 4: poprawna, drobne braki (np. brak testu prostego przypadku);
- 3: działa w typowym przypadku, ale ma lukę w przypadku brzegowym albo ryzyko, które trzeba poprawić przed merge;
- 2: błąd logiki albo bezpieczeństwa, który wyjdzie w normalnym użyciu;
- 1: zmiana psuje istniejące zachowanie albo nie robi tego, co zapowiada.

Odpowiedz wyłącznie obiektem JSON w jednej linii: {"ocena": <1-5>, "uzasadnienie": "<jedno zdanie>"}.
Nie uruchamiaj narzędzi.
