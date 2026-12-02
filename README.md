# Fűtés ütemező (Home Assistant)

Naptáras fűtési ütemező és termosztát Home Assistanthoz: szobánként összepárosítasz egy **hőmérőt** egy **okos konnektorral**, megrajzolod a napi hőmérsékleti sémát, a háttérprogram pedig ennek megfelelően kapcsolja a fűtést.

> **Figyelem:** ez egy hobbi-, kísérleti projekt. Használat előtt olvasd el a lap alján a **Felelősség kizárása** részt.

## Főbb funkciók

- **Grafikus szerkesztő** az oldalsáv „Fűtés" menüpontja alatt: a vízszintes tengely az idő, a függőleges a hőmérséklet. Pontot jobb kattintással (érintőn hosszú nyomással) lehet felvenni, módosítani vagy törölni.
- **Naptáras séma:** minden naphoz külön séma tartozik. A napok kijelölhetők (Ctrl / Shift + kattintás, hét vagy hónap kijelölése), és a szerkesztett nap sémája átmásolható a kijelöltekre. A sémával rendelkező napokat pötty jelzi.
- **Listanézet:** a „Fűtés” megnyitásakor a párosítások listája látszik (hőmérő, mért érték, célhőfok, konnektorok állapota és fogyasztása, hibajelzés). Egy sorra kattintva megnyílik az adott hőmérő grafikonos szerkesztője.
- **Hőmérő–konnektor párosítás:** egy hőmérőhöz **több konnektor** is párosítható, de egy hőmérő és egy konnektor egyszerre csak egy párosításban szerepelhet. A párosítás bármikor szerkeszthető vagy felbontható, a választható eszközök listáját te állítod be.
- **Mért hőmérséklet** a grafikonon a Home Assistant előzményeiből (ha az előzmény nem elérhető, az 5 perces statisztikából), a célhőfok lépcsős görbéje mellett, valamint a konnektor(ok) **pillanatnyi teljesítménye** a kártya fejlécében (ha a konnektor méri).
- **Színezett görbe:** 20 °C alatt kék, 20–22 °C között zöld, 22 °C fölött piros.
- **Hibajelzés és védelem:** a lista minden sora jelzi az állapotot. *Hiba* (a vezérlés leáll, és kézzel kell törölni), ha a szoba hőmérséklete a megadott ideig (alapból 20 percig) a célhőfok fölött marad, **és** a konnektor be van kapcsolva és fogyaszt. Kikapcsolt konnektor mellett a magas hőmérséklet nem hiba. Ha a hőmérő (alapból) 1 órája nem küldött adatot, vagy egy entitás nem elérhető, a konnektor kikapcsol, és jelzés jelenik meg a listában, a grafikonon és egy Home Assistant értesítésben.
- **„Minden fűtés ki" gomb:** az összes párosított konnektort kikapcsolja, és szünetelteti a szabályozást.
- Telefonon és asztali gépen is használható, nappali és esti színvilággal.

## Követelmények

- Home Assistant 2024.7.0 vagy újabb.
- HACS (a telepítéshez).
- Hőmérséklet-érzékelők és kapcsolható konnektorok (például Zigbee-eszközök), amelyek entitásként megjelennek a Home Assistantban.
- A fogyasztás-alapú hibafelismeréshez teljesítménymérős konnektor ajánlott (például Sonoff S60ZBTPF). Nélküle is működik, de akkor csak a kapcsolóállapotot veszi figyelembe.
- Az **Előzmények** (History) funkció, ha a mért hőmérsékletet látni szeretnéd a grafikonon.

## Telepítés HACS-szel

1. HACS → ⋮ (jobb felső menü) → **Egyéni tárolók** → add meg ennek a tárolónak az URL-jét, kategória: **Integráció** → Hozzáadás.
2. Keresd meg a „Fűtés ütemező"-t a HACS-ben, és töltsd le.
3. Indítsd újra a Home Assistantot.
4. Beállítások → Eszközök és szolgáltatások → **Integráció hozzáadása** → **Fűtés ütemező**.
5. Az oldalsávban megjelenik a **Fűtés** menüpont.

Frissítés: HACS → Fűtés ütemező → ⋮ → **Frissítés információ**, majd **Újratöltés (Redownload)**, végül indítsd újra a Home Assistantot. Az aktuális verziószám az oldal fejlécében, a nevem mellett látszik; ha a felület és a háttérprogram verziója eltér, a szám pirosra vált.

## Használat röviden

1. Nyisd meg a **Fűtés** menüpontot, és az „+ Új párosítás” gombbal hozd létre a párosításokat (először a „Választható eszközök…” listában jelöld meg, mely entitások jelenjenek meg). Egy hőmérőhöz több konnektort is kiválaszthatsz.
2. Kattints a lista egy sorára: a grafikonon jelölj ki egy napot a naptárban, és rajzold meg a sémát. Minden pont egy időpontot és az attól érvényes célhőfokot jelenti, a következő pontig.
3. A kész sémát másold át a többi napra.
4. Állítsd be a **Védelem** határait a párosítások ablakának alján.

## Hogyan működik a szabályozás?

- A háttérprogram **percenként** összeveti a mért hőmérsékletet a séma aktuális célhőfokával. A konnektort bekapcsolja, ha a mért érték a célhőfok alatt van 0,3 °C-nál nagyobb mértékben, és kikapcsolja, ha eléri vagy meghaladja a célhőfokot (hiszterézis).
- Ha az adott időpontra **nincs séma**, a konnektor ki van kapcsolva.
- Két be- és kikapcsolás között legalább 3 perc telik el, kivéve a leállítást és a séma szerkesztése utáni azonnali kiértékelést.
- Ha a hőmérő adata érvénytelen vagy régi, a konnektor(ok) biztonsági okból kikapcsol(nak).
- A teljesítménymérőt a konnektor eszközéhez tartozó, teljesítmény (W) típusú entitásból veszi, ha van ilyen.
- A beállításokat a Home Assistant tárolja (a `.storage` mappában). Az integráció **nem küld adatot külső szerverre**.

## Ismert korlátok

- Csak fűtésre készült, hűtésre nem.
- Az integráció egyszer adható hozzá a Home Assistanthoz; ez az egy példány tetszőleges számú hőmérőt és konnektort kezel.
- A konnektorokat a `homeassistant.turn_on` és `homeassistant.turn_off` szolgáltatással kapcsolja, ezért kapcsolóként (switch) viselkedő entitásokkal használható.
- Az integráció nem rendelkezik tanúsított biztonsági funkciókkal, és nem helyettesíti a fűtőtest saját hőkorlátozóját vagy más védelmi eszközöket.

## Felelősség kizárása

**Kérlek, olvasd el figyelmesen, mielőtt használni kezded.**

1. **„Ahogy van" alapon.** A szoftver **garancia nélkül**, „ahogy van" (as is) alapon készült és kerül megosztásra, bármiféle kifejezett vagy hallgatólagos szavatosság nélkül, beleértve (de nem kizárólagosan) a használhatóságra, egy adott célra való alkalmasságra, a megbízhatóságra és a hibamentességre vonatkozó szavatosságot. A szoftver hibákat tartalmazhat.
2. **A felelősség a felhasználóé.** A szoftver használata teljes mértékben **a saját felelősségedre** történik. A szerző a vonatkozó jogszabályok által megengedett legteljesebb mértékben **kizár minden felelősséget** a szoftver használatából vagy használhatatlanságából eredő bármilyen kárért, ideértve (de nem kizárólagosan) a tűz- és vagyoni károkat, a sérüléseket, az energiaköltségeket, az eszközök meghibásodását, az adatvesztést és a következményi károkat.
3. **Fűtőberendezések vezérlése fokozott kockázattal jár.** A hibás beállítás, a szoftverhiba, a Home Assistant, a hálózat, a Zigbee-kapcsolat, az érzékelő vagy az okos konnektor meghibásodása, az áramkimaradás vagy a nem megfelelő telepítés miatt a fűtés **nem kapcsolhat ki, vagy váratlanul bekapcsolhat**. Egy leállt Home Assistant nem tud lekapcsolni semmit, és a konnektor az utolsó állapotában maradhat.
4. **Nem biztonsági eszköz.** Az integráció **védelmi funkciói** (adathiány-jelzés, túlmelegedés-figyelés, „minden fűtés ki" gomb) **kiegészítő jellegűek**, és nem helyettesítik a fűtőtest saját hőkorlátozóját, a túlmelegedés elleni védelmet, a biztosítékot, az érintésvédelmet vagy bármilyen tanúsított biztonsági berendezést. **Ne kapcsold ki, ne kerüld meg** ezeket, és ne bízd a biztonságot kizárólag erre a szoftverre.
5. **Villamos biztonság.** A hálózati feszültségű berendezések beszerelését, átalakítását és bekötését **képesített villanyszerelővel** végeztesd. A konnektor névleges terhelhetősége legyen nagyobb a csatlakoztatott fűtőtest teljesítményénél, ne használj elosztót, és csak a gyártó előírásai szerint használd az eszközöket.
6. **Felügyelet nélküli üzem.** Az éles használat előtt alaposan tesztelj egy ártalmatlan fogyasztóval (például lámpával), az első időszakban figyeld a működést, és csak ezután bízd a rendszerre a fűtést. Fontold meg füstjelző és szén-monoxid-érzékelő használatát is.
7. **Támogatás.** A szerző nem vállal kötelezettséget a hibajavításra, a továbbfejlesztésre, a támogatásra vagy a más szoftverekkel (Home Assistant, HACS, Zigbee-integrációk) való kompatibilitás fenntartására. A Home Assistant frissítései megszakíthatják a működést.
8. **Harmadik felek.** Ez a projekt nem áll kapcsolatban a Nabu Casa, a Home Assistant, a HACS, a Nobø vagy a Sonoff cégekkel, és nem hivatalos termékük. A márkanevek a tulajdonosaik védjegyei.

A szoftver telepítésével és használatával **elfogadod** a fentieket. Ha nem fogadod el, ne használd a szoftvert.

## Licenc

Ha a tárolóban van `LICENSE` fájl, a szoftverre az abban foglalt feltételek vonatkoznak. Ennek hiányában a szerző minden jogot fenntart.

---

### English summary

A calendar-based heating scheduler for Home Assistant that pairs a temperature sensor with a smart plug and switches the plug according to a drawn schedule.

**Disclaimer:** This is an experimental hobby project provided *as is*, without warranty of any kind. You use it entirely at your own risk; the author accepts no liability for any damage, injury, fire or loss arising from its use. Controlling heating appliances is potentially dangerous: the software's protection features are **not** safety devices and do not replace the appliance's own thermal cut-outs or certified safety equipment. Have mains wiring done by a qualified electrician.
