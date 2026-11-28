# Fűtés ütemező (Home Assistant)

Naptáras fűtési séma, hőmérő–konnektor párosítás, védelem és „minden fűtés ki" gomb Home Assistanthoz.

## Telepítés HACS-szel
1. HACS → ⋮ → Egyéni tárolók → ennek a tárolónak az URL-je, kategória: **Integráció**.
2. Töltsd le a „Fűtés ütemező"-t, majd indítsd újra a Home Assistantot.
3. Beállítások → Eszközök és szolgáltatások → Integráció hozzáadása → **Fűtés ütemező**.
4. Az oldalsávban megjelenik a **Fűtés** menüpont.

## Működés
- A szerkesztőben (Fűtés menüpont) megadod a napi sémákat, és párosítasz egy hőmérőt egy konnektorral.
- Percenként a háttérprogram összeveti a mért hőmérsékletet a séma célhőfokával, és ennek megfelelően kapcsolja a konnektort (±0,3 °C hiszterézis).
- Nincs séma erre az időre → a konnektor ki van kapcsolva.
- Védelem: ha a hőmérő nem küld friss adatot, vagy a szoba a határ fölött marad és nem hűl, a konnektor leáll, és figyelmeztetés jelenik meg.
- „Minden fűtés ki": az összes párosított konnektort kikapcsolja, és szünetelteti a szabályozást.
- Ez nem helyettesíti a fűtőtest saját hőkorlátozóját és biztonsági elemeit.
