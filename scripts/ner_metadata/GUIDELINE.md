# Annotation guideline: entities for metadata

DRAFT v0.7, 2026-12-02 (v0.1, 2026-11-23, had decisions 1 to 7; v0.2 added 8 to
10; v0.3 added 11 to 13; v0.4 added 14 to 18; v0.5 added 19; v0.6 added 20 to 24;
v0.7 added 25). Decisions are
recorded at the end with their reasons. The
second annotator labels the agreement sample from this document alone, so anything
not written here is not part of the guideline.

Every example is `<article_id>#<paragraph_id>` and occurs in that paragraph.
Examples without a reference come from sources not yet parsed.

## What to label

Body paragraphs only. Not the title, byline, headings, footnotes (paragraphs that
start `[fnN]`, which includes reference and reading lists, and the asterisk notes on
CFR pages, paragraphs that start `*`, `**`, `**/` and so on), image captions,
disclaimers or legal footers, or the link targets of hyperlinks (decision 3).

Label a span only when it **names** something. Generic mentions are out:
"central banks" (`de-reservification-not-de-dollarization#p37`), "money market
funds", "the banks".

## The four types

### person

A named individual. A bare surname counts.

- "Bessent" or "Scott Bessent" (`de-reservification-not-de-dollarization#p46`)
- "Chad Brown" (`chinas-record-manufacturing-surplus#p12`): his misspelling of Bown.
  Label what is written; linking variants comes later.

### organization

A government body, central bank, international organization, firm, outlet or
research institute.

- "PBOC" (`de-reservification-not-de-dollarization#p6`), "People's Bank of China"
  (`the-confidence-machine#p6`)
- "IMF" (`china-never-stopped-managing-its-trade#p5`)
- "the Fed", span "Fed" (`lessons-phase-one-trade-war-china#p11`)
- "UBS" (`what-difference-week-or-weekend-makes#p13`)
- "The Economist" (`is-chinas-surplus-really-shrinking#p1`)
- "Bridgewater" (Citadel)
- "Banxico" even as a venue, as in "a meeting held at Banxico" (decision 6).

### place

A country, territory, city or named subdivision, a named region, or a grouping of
economies used as one unit.

- "Hong Kong" (`chinas-stealth-trade-surplus#p17`)
- "euro area" (`when-it-comes-exporting-manufactures-europe-now-one-mars#p10`)
- "Beijing" meaning the government (`the-confidence-machine#p14`): still a place.
- "GCC" in "the smaller GCC countries" (`not-one-emerging-market-financial-crisis-many#p10`)
- "EU" even when it acts, as in raising tariffs
  (`china-also-fighting-trade-war-europe-and-winning#p1`); likewise "G7"
  (`chinas-stealth-trade-surplus#p28`), BRICS and OPEC (decision 2).
- "Silicon Valley" meaning the tech industry (Citadel), "Jackson Hole" meaning the
  Fed conference (GMN): the written place name is a place (decision 4).

A country's name used as a modifier is still its name: in "UK economy" or "U.S.
economy", "UK" or "U.S." is a place and the noun after it is outside the span.

Not a place: physical geography (oceans, seas, rivers, mountains). "Both sides of the
Atlantic" (FiNER-ORD train 11) is not labelled: an ocean is not an economy and has no
ISO 3166 code. FiNER-ORD labels it LOC.

Not a source: an indicator named generically ("the latest GDP figures", "CPI"). Only a
named release or dataset is a source.

Not a place: demonyms. "Chinese" in "Chinese exports"
(`china-also-fighting-trade-war-europe-and-winning#p22`) or "the Chinese state"
(`china-never-stopped-managing-its-trade#p32`) is not labelled (decision 1).

### source

A named report, statistical release, database or index that numbers come from.

- "COFER" (`de-reservification-not-de-dollarization#p3`)
- "External Sector Report" and "WEO", the IMF's reports
  (`chinas-massive-surplus-everywhere-yet-imf-still-has-trouble-seeing-it-clearly#p15`)
- "UN Comtrade", one span (`chinas-record-manufacturing-surplus#p7`; decision 11)
- "S&P 500" (Citadel), "Topix" and "Nikkei 225 Stock Average" (FiNER-ORD train 80).
  An index's number is part of its name ("FTSE 100"), and so is a capitalised
  "Index" or "Average" ("Stoxx Europe 600 Index", "Nikkei 225 Stock Average"); a
  lower-case generic word after it is not ("the S&P 500 index" is "S&P 500"). "The Nikkei rose" is the index, a source;
  Nikkei Inc. buying the FT is the company, an organization (decision 6).
  FiNER-ORD leaves indices O.
- "Ramp AI Index" if named; "Ramp" in "Ramp's latest update" (Citadel) is an
  organization (decision 5).

## Span rules

1. **Titles are outside the span.** "President Trump" is labelled "Trump"
   (`chinas-stealth-trade-surplus#p4`).
2. **Possessives are outside the span.** "China's surplus" is labelled "China"
   (`chinas-stealth-trade-surplus#p1`).
3. **Take the longest name, and do not label inside it.** "Central Bank of China
   (CBC)" (`de-reservification-not-de-dollarization#p9`) is one organization, with
   no place inside it. It is also Taiwan's central bank, which is why a name is not
   split into its parts. "CBC" in the brackets is a second organization span.
4. **An organization and its data are two spans.** "the IMF's data"
   (`chinas-massive-surplus-everywhere-yet-imf-still-has-trouble-seeing-it-clearly#p5`)
   is "IMF" as organization; "data" is not a name. "the IMF's COFER data" would be
   IMF (organization) and COFER (source).
5. **"The" is outside the span** unless it is part of the name ("The Economist").
   A capitalised common noun is not a name: "the Government's deficit" is not
   labelled. A department's short name is a name: "Treasury" meaning the U.S.
   Treasury is an organization, but "China's Treasury holdings" (the bonds) is not. Titles and offices are not labelled either,
   including the institution inside them: in "Chancellor of the Exchequer, Norman
   Lamont (now Lord Lamont)" only "Norman Lamont" and "Lamont" are labelled (FiNER-ORD
   train 11).
6. **Label every mention**, not only the first.
7. **An abbreviation's full stop is part of the name**: "Mizuho Securities Co." and
   "U.S." end with their dot.
8. **Datelines and bylines inside the text are boilerplate**: "By GNA Accra, Aug. 6"
   and "From AUGUSTINE OSAYANDE in Abuja, Nigeria (CAJ News)" are not labelled
   (FiNER-ORD train 125 and 116).

## Decisions (2026-11-23)

1. **Demonyms are not entities.** Measured over the 26 parsed articles: 221 demonym
   mentions, and only 9 article–demonym pairs where the country is not also named
   (some of them "Saudi" inside a name). Labelling them would cost 221 spans and barely
   change an article's place list.
2. **Groupings of states are always place**, whether they act or are an aggregate.
   One rule with no reading for intent, consistent with "euro area" and "GCC
   countries", and easier for two labellers to agree on.
3. **Body paragraphs only.** Footnotes and captions are out for v1. Captions name
   data sources ("Source: PBOC") and may later belong in the record's `figures[]`
   rather than in NER.
4. **A place name standing for something else is still a place**, consistent with
   "Beijing" meaning the government.
5. **A firm is an organization and its named data product is a source.** This
   follows span rule 4.
6. **Label what the name names, not its role in the sentence.** An institution's name
   is an organization even when used as a venue: "a meeting held at Banxico", "a
   conference at the St. Louis Fed", "at the Italian Embassy". A building's name is a
   place even when it stands for an institution: "Parliament House", "the White House
   said". Reason: the entity list gives each entity one ID and one type, so a type that
   changed with the sentence would split one entity in two; and it leaves nothing to
   read for intent. FiNER-ORD labels venues by role, and not consistently.
7. **A political party is an organization**: "Democrats" and "Republicans" as the
   parties (Citadel), "Labor", "Liberal", "Coalition" (Australian parties in FiNER-ORD).
   A named body, like any other. Following decision 6, a mention that means the
   party's voters or members ("86% of Democrats" in a survey) is still the party's
   name and is labelled too. Lower-case uses are not names ("liberal policies").

## Decisions (2026-11-25), from the first review pass

8. **Named agreements and policies are not entities, and nothing inside them is
   labelled**: "NAFTA" (`trumps-tax-success-expense-his-trade-agenda#p18`), "China
   2025" for Made in China 2025 (`lessons-phase-one-trade-war-china#p3`, where
   "China" stays unlabelled). None of the four types fits, and labelling the place
   inside one would be labelling inside a longer name (span rule 3). A deal described
   rather than named is not affected: the place names in the description are
   labelled as usual.
9. **Physical geography stays unlabelled even when it stands for economies**:
   "the global (or north Atlantic) crisis"
   (`trumps-tax-success-expense-his-trade-agenda#p3`). This keeps the rule under
   "place" with no exception; decision 4 covers place names, and an ocean is not one.
10. **A person's name in front of their government is a person**: "Trump
    administration" is "Trump" (person), and "administration" is not labelled
    (`trumps-tax-success-expense-his-trade-agenda#p14`). This applies decision 6:
    the name names the person.

## Decisions (2026-11-25), from the second review pass

11. **A data product whose own name contains its publisher's is one source span**:
    "UN Comtrade" (`chinas-record-manufacturing-surplus#p7`), not UN plus Comtrade.
    Span rule 3 (the longest name) wins over span rule 4, which is for the
    possessive form ("the IMF's COFER data").
12. **A name that is both a body of water and a grouping of states follows its
    meaning in the sentence**: "oil exporters like Russia and the Gulf"
    (`chinas-record-manufacturing-surplus#p6`) is the Gulf states, a place
    (decision 2). The same word for the water itself is unlabelled (decision 9).
13. **A heading the parser kept as a paragraph is still a heading**, and headings are
    out of scope: "Part 2: Is Beijing Stupid or Something? (WIP)"
    (`the-confidence-machine#p108`) and "Part 1: The Confidence Machine"
    (`the-confidence-machine#p4`) are not labelled.

## Decisions (2026-11-26), from the training pre-labels

14. **A named report series is a source**: "Global Money Notes"
    (`gmn-17-the-crapo-act-and-the-target-rate#p13`), not an outlet.
15. **The title of a report or paper is a source, and nothing inside it is
    labelled**: "Geneva Report" (`whats-the-renminbi-got-to-do-with-it#p1`), "Bagehot
    Was a Shadow Banker" (`gmn-lombard-street-and-commodities#p54`), "Concentrated
    Ambiguity" (`not-one-emerging-market-financial-crisis-many#p14`). Books, plays and
    other works are not labelled ("Lombard Street", "Merchant of Venice",
    `gmn-lombard-street-and-commodities#p64`).
16. **A named benchmark is a source, like an index**: rates and price benchmarks as
    well as stock indices. "Libor", including in "Libor-OIS"
    (`gmn-3-flying-blind#p116`); "WTI" (`slouching-toward-phase-one#p30`); "Brent"
    (`not-one-emerging-market-financial-crisis-many#p2`); "ISM" for the ISM index
    (`gmn-3-flying-blind#p3`).
17. **A financial centre's short name standing for the industry is a place**
    (decision 4): "the City" for London's (`why-didnt-tariffs-push-us-dollar#p5`) and
    "the Street" for Wall Street (`gmn-3-flying-blind#p141`).
18. **Smaller calls confirmed**: a place name inside a currency name is a place
    ("Taiwan" in "Taiwan dollar", `de-reservification-not-de-dollarization#p10`);
    "Fund" meaning the IMF is an organization
    (`whats-the-renminbi-got-to-do-with-it#p30`); "NIEs", the newly industrialised
    economies as a group, is a place (decision 2,
    `why-global-trade-imbalances-could-get-worse-they-get-better#p29`).

## Decisions (2026-11-26), from the source test review

19. **An agency that publishes data is an organization, even when it is cited for
    its numbers; its named publications are sources.** "according to SAFE, the
    average return ... was 3.35 percent"
    (`china-isnt-shifting-away-dollar-or-dollar-bonds#p13`) is SAFE as an
    organization. In "SAFE’s 2020 Annual Report" (`#p14`), SAFE is an organization
    and "Annual Report" is a source (decision 15; span rule 4). An outlet cited as
    the origin of a report is an organization too: "reported by Caixin and the
    Financial Times"
    (`three-questions-about-chinas-hidden-foreign-exchange-assets#p27`). This
    applies decision 6, which labels a name by what it names and not by its role, and
    it means each entity gets one type. A lower-case generic reference ("the Survey
    data", "annual report") is not labelled. Many organizations can serve as
    sources; this rule keeps the label on the organization. Revisit it if the
    metadata needs a separate "cited as source" flag. That would be a relation
    between an organization and a claim, not a fifth entity type.

## Decisions (2026-11-26), from the new test sets (Fishman, GMN, Citadel)

20. **A place name inside the name of a structure, project or event is still a
    place**, like "Taiwan" in "Taiwan dollar" (decision 18): "Medog" in "Medog
    Hydropower Station" (`just-the-faqs-a-deep-dive-on-chinas#p3`), "Mainling" in
    "Mainling Dam" (`#p37`), "Tibet" in "Tibet Travel Permit" (`#p23`), "Assam" and
    "Tibet" in "the 1950 Assam-Tibet earthquake" (`#p84`). The structure or event
    itself is not labelled, because none of the four types fits. Decision 8 still
    covers named agreements and policies. A dam named after its town names the
    town, which is not true of a place name inside an agreement. A river or other
    physical feature is the exception: it stays unlabelled as a whole, including
    the place name inside it ("Yiwu River", `yiwu-what-globalization-actually#p60`;
    decision 9 and span rule 3).
21. **A named building, market hall or complex is a place** (decision 6): "Yiwu
    International Trade City", "New Energy Products Hall"
    (`yiwu-what-globalization-actually#p44`). With a lower-case generic word after
    the name, the span is the name only ("the New Energy Products hall", `#p54`).
22. **A named news programme is an outlet, and so an organization**: "Xinwen
    Lianbo" (`just-the-faqs-a-deep-dive-on-chinas#p40`), as are platforms ("X" in
    "Twitter/X", `did-li-keqiang-really-say-600-million#p1`).
23. **A capitalised short name for a specific body is an organization**, as with
    "Fund" for the IMF (decision 18): "the Board" meaning the Fed's Board of
    Governors (`gmn-30-singularity#p69`). A named account is not an entity:
    "Treasury General Account" is not labelled, including "Treasury" inside it
    (`gmn-4-a-tool-of-their-own-the-foreign-rrp-facility#p19`).
24. **Smaller calls**: an author's own note series is a source like Global Money
    Notes (decision 14), so "Dispatch" (`gmn-bretton-woods-iii#p12`). A person's
    name in front of an idea is a person (decision 10), so "the Jevons argument"
    (`from-agentic-to-agency-risks#p2`). "US" in "US$14,900" is a place
    (decision 18). A title given in two languages is two source spans
    (`is-beijing-stupid-or-something-the#p14`). A series name that contains its
    publisher's is one span (decision 11), so "BIS Working Paper"
    (`is-beijing-stupid-or-something-the#p42`). An edition or date after a title
    is outside the span. In "Central and West Asia" only "West Asia" is a span,
    because the elided "Central [Asia]" is not a name as written.

## Decisions (2026-12-02), from the agreement sample

25. **A capitalised name for a specific body, or for a fixed set of bodies, is an
    organization**, extending decision 23: "Reserve Bank" and "Reserve Banks" for the
    Federal Reserve Banks, including "Federal Reserve Banks"
    (`jefferson20241009a#p7`, `#p20`), and "their local Reserve Bank" (`#p21`), which
    names one bank fixed by context as "the Fed" does. A named set of organizations
    is an organization as a named grouping of states is a place (decision 2). The
    same words generic or lower case stay unlabelled ("central banks", "a reserve
    bank"). Settled after the second annotator labelled these as organizations where
    the gold had left them out.
