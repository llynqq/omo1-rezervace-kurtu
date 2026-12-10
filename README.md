# Rezervace a využití kurtu

Prototyp k úkolu Ú6 z předmětu KIT/OMO1 na UHK. Hráč si rezervuje kurt, recepce ověří příchod a úhradu a po hře přijme vypůjčené vybavení. V týdenním ukázkovém kalendáři jsou tři badmintonové kurty, tenis a squash. Rozpis používá fiktivní dostupnost, tarify a blokace tréninků. Squash je pro test prázdné nabídky 10. prosince uzavřený.

## Spuštění

Stačí Python 3.9 nebo novější. Stáhni repozitář přes **Code → Download ZIP**, rozbal ho a ve složce s aplikací spusť příkaz:

```shell
python app.py
```

Na Windows funguje také `py app.py` nebo dvojklik na `spustit.cmd`. Otevři v prohlížeči **http://127.0.0.1:8000**. Příkaz `python app.py --port 8080` zvolí jiný port. Aplikace běží na místním počítači, pro chod nepotřebuje internet ani instalaci balíčků. Databáze `hala.sqlite3` se vytvoří při prvním spuštění a její obsah zůstane i po restartu.

## Vyzkoušení návštěvy

1. Na kartě **Rezervace** klikni 10. prosince na badmintonový kurt **B1 v 17:00**. Pod rozpisem zkontroluj čas **17:00–18:00**, cenu **280 Kč** a potvrď rezervaci. Zobrazí se její číslo, kód a platební reference.
2. Zvol **Přejít na recepci**, přihlas se ukázkovým PINem **2468** a klikni na **Ověřit rezervaci**. Přechod z potvrzení už do formuláře vložil kód. Při ručním dohledání zadej číslo rezervace nebo jméno a e-mail z rezervace.
3. V **Hodinách haly** nastav **17:00**. Nech potvrzení pokladny, zadej např. **TX-101** a klikni na **Zapsat výsledek**. Zaškrtni vydaný klíč a povol vstup.
4. Nastav **17:55** a klikni na **Vrátit Klíč K12**. U návštěvy uvidíš čas a důvod uzavření.

Pro nový průchod použij dole na recepci **Začít nový test**. Potvrzením se vyčistí zdejší cvičné rezervace a testovací čas se vrátí na 10. prosince v 15:00. Pro rezervaci na jiný den nastav příslušné datum také v **Hodinách haly**. Každé políčko v rozpisu udává dostupnost začátku hodinové rezervace. Třicetiminutové rozestupy umožní začít v celou i v půl.

### Dvě výjimky pro předvedení

- **Výpadek pokladny.** Vyber „Pokladna neodpověděla“. Vstup zůstane zablokovaný. Pak zvol „Ručně doloženo“, zadej původní ID transakce, správnou referenci, částku a číslo dokladu. Po pozdějším „Potvrzeno pokladnou“ se stejnými údaji má v interním přehledu zůstat jediný zápis.
- **Hráč ještě drží raketu.** Vydej klíč i raketu. Vrať klíč v 17:50 a nastav 18:00. Návštěva zůstává otevřená s raketou R07. Až po jejím vrácení v 18:05 se uzavře. Bez vydaného vybavení se návštěva uzavře přesně na konci termínu.

## Opakování ověření

| Příkaz | Co zkontroluje |
| --- | --- |
| `python overeni.py` | Testy přes HTTP pro AK01 až AK09 a AK11 z Ú5 a pro vícedenní rozpis. Patří sem souběh rezervací, dvojí doručení platby i přístup k interním údajům. |
| `python overeni_ui.py` | V prohlížeči otevři **http://127.0.0.1:8001** a stiskni **Spustit ověření**. Test projde formuláře a pro AK10 měří deset načtení ve 30 současných zobrazeních. Výsledky vypíše stránka i terminál. |

Každý způsob ověření používá vlastní dočasnou databázi. Pokladna i čas jsou v prototypu simulované. Potvrzení se zobrazí na stránce. Ukázkový PIN slouží k přepínání rolí s fiktivními daty, přístup k interním údajům kontroluje server. Pro reálnou halu by bylo třeba připojit pokladnu a osobní účty recepčních a potvrdit pravidla pro výdej více předmětů.

Protokol k Ú6 zachycuje i první měření z [verze před rozšířením kalendáře](../../commit/a0a04cd64353f90805ff719669634f844d213bab).
