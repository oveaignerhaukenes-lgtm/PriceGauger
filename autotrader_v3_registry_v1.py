from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class StrategySpecV3:
    key: str
    label: str
    description: str
    runtime_key: str | None = None
    runtime_ready: bool = False


@dataclass(frozen=True, slots=True)
class ModifierSpecV3:
    key: str
    label: str
    description: str
    configurable: bool = True


STRATEGIES_V3 = (
    StrategySpecV3(
        "pricetrend-1","PriceTrend #1 · SMA/ATR/ER · Tech100 · SIM",
        "Tech100-only research: completed 5m SMA9/21 direction, 21SMA slope, "
        "12-bar directional efficiency, 14-bar ATR trail; completed 2m SMA9 timing. "
        "One legal tranche, price-first exits. Historical replay only, NO LIVE authorization.",
        "pricetrend-1-v1",True),
    StrategySpecV3(
        "sma-9-21-baseline","SMA 9/21 · 2m · Baseline SIM",
        "Tech100-only benchmark: simple 2m SMA9 vs SMA21, one legal tranche. "
        "No ATR/trend efficiency or live authority.",
        "sma-9-21-2m-baseline-v1",True),
    StrategySpecV3("hunter-tick-v1","Hunter · LIVE tick","Ekte Saxo Tech100 BBO: 8p/8s impuls; FLAT ved utmattelse, én minste tranche. V3 sikker eksekvering; separat kontoarming.","hunter-tick-live-v1",True),
    StrategySpecV3("rabid-dog-tick-v1","Rabid Dog · LIVE tick (begrenset)","Saxo BBO hysterese, V3 CLOSE→FLAT→OPEN, én tranche, ordrekvote og separat arming.","rabid-dog-tick-live-v1",True),
    StrategySpecV3(
        "impulse-catcher-long-v1","Impulse Catcher · LONG/FLAT · 1s BBO",
        "Tech100 UIC 4912: ensidig LONG ved unormal 3s/10s kurshastighet, "
        "dynamisk retrace-/utmattelsesexit. En minste tranche; ingen "
        "strategisk tapsgrense. Account Loss Lock er valgfri og separat. "
        "PAPER-mot-LIVE må verifiseres med ekte fills. Separat kontoarming.",
        "impulse-catcher-long-tick-v1",True),
    StrategySpecV3(
        "impulse-catcher-short-v1","Impulse Catcher · SHORT/FLAT · 1s BBO",
        "Tech100 UIC 4912: ensidig SHORT ved unormal 3s/10s kurshastighet, "
        "dynamisk retrace-/utmattelsesexit. En minste tranche; ingen "
        "strategisk tapsgrense. Account Loss Lock er valgfri og separat. "
        "PAPER-mot-LIVE må verifiseres med ekte fills. Separat kontoarming.",
        "impulse-catcher-short-tick-v1",True),
    StrategySpecV3(
        "impulse-catcher-long-v1-1","Impulse Catcher v1.1 · LONG/FLAT · dataflyt",
        "Samme impuls- og retrace-regler som v1. Henter opptil 120s faktisk "
        "Saxo 1s BBO ved forsinket V3-evaluering, uten falske datagap fra "
        "12s avkutting. Tåler opptil 8s mellom ferske kurser og starter ikke "
        "en ny impuls på et ufullstendig intervall. Opt-in; ingen automatisk LIVE-arming.",
        "impulse-catcher-long-tick-v1-1",True),
    StrategySpecV3(
        "impulse-catcher-short-v1-1","Impulse Catcher v1.1 · SHORT/FLAT · dataflyt",
        "Samme impuls- og retrace-regler som v1. Henter opptil 120s faktisk "
        "Saxo 1s BBO ved forsinket V3-evaluering, uten falske datagap fra "
        "12s avkutting. Tåler opptil 8s mellom ferske kurser og starter ikke "
        "en ny impuls på et ufullstendig intervall. Opt-in; ingen automatisk LIVE-arming.",
        "impulse-catcher-short-tick-v1-1",True),
    StrategySpecV3(
        "impulse-catcher-long-v1-2","Impulse Catcher v1.2 · LONG/FLAT · senere exit",
        "Samme inngang og BBO-dataflyt som v1.1; normal retrace-utgang venter "
        "6s uten ny topp i stedet for 2s. Akutt reversering lukker fortsatt straks. "
        "Eksperimentell; ingen automatisk kontobytte eller LIVE-arming.",
        "impulse-catcher-long-tick-v1-2",True),
    StrategySpecV3(
        "impulse-catcher-short-v1-2","Impulse Catcher v1.2 · SHORT/FLAT · senere exit",
        "Samme inngang og BBO-dataflyt som v1.1; normal retrace-utgang venter "
        "6s uten ny bunn i stedet for 2s. Akutt reversering lukker fortsatt straks. "
        "Eksperimentell; ingen automatisk kontobytte eller LIVE-arming.",
        "impulse-catcher-short-tick-v1-2",True),
    StrategySpecV3(
        "impulse-catcher-long-v1-3","Impulse Catcher v1.3 · LONG/FLAT · bekreftet exit",
        "v1.2 sin 6s venting samt 3s vedvarende motbevegelse over "
        "støyjustert retracegrense. Akutt reversering lukker straks. "
        "Eksperimentell; ingen automatisk kontobytte eller LIVE-arming.",
        "impulse-catcher-long-tick-v1-3",True),
    StrategySpecV3(
        "impulse-catcher-short-v1-3","Impulse Catcher v1.3 · SHORT/FLAT · bekreftet exit",
        "v1.2 sin 6s venting samt 3s vedvarende motbevegelse over "
        "støyjustert retracegrense. Akutt reversering lukker straks. "
        "Eksperimentell; ingen automatisk kontobytte eller LIVE-arming.",
        "impulse-catcher-short-tick-v1-3",True),
    StrategySpecV3("impulse-catcher-long-v1-4","Impulse Catcher v1.4 · LONG/FLAT · justerbar",
        "Ekte 1s Saxo BBO. Justerbare entry/hold/exit, ATR og indikatorfiltre. Akutt reversering overstyrer hold. En lovlig tranche; ingen automatisk LIVE-arming.",
        "impulse-catcher-long-tick-v1-4",True),
    StrategySpecV3("impulse-catcher-short-v1-4","Impulse Catcher v1.4 · SHORT/FLAT · justerbar",
        "Ekte 1s Saxo BBO. Justerbare entry/hold/exit, ATR og indikatorfiltre. Akutt reversering overstyrer hold. En lovlig tranche; ingen automatisk LIVE-arming.",
        "impulse-catcher-short-tick-v1-4",True),
    StrategySpecV3(
        "hyper-chase-10s-fast","HyperVigilant Chase 10s · FAST",
        "LIVE: ekte Saxo Tech100 bid/ask 1s, 10s impuls >=4,5bp + støy/spread-filter. Umiddelbart LONG/SHORT-mål; V3 lukker og bekrefter FLAT før motsatt OPEN, ingen strategisk cooldown. Ingen 10s utførelsesgaranti.",
        "hyper-chase-10s-fast-v1",True,
    ),
    StrategySpecV3(
        "hyper-chase-10s-filtered","HyperVigilant Chase 10s · FILTERED",
        "LIVE: ekte Saxo Tech100 bid/ask 1s, >=8bp og konsistent retning i begge 5s-halvdeler. Motsatt mål uten signalpause, ordinær Saxo CLOSE/RECONCILE/OPEN; ingen 10s utførelsesgaranti.",
        "hyper-chase-10s-filtered-v1",True,
    ),
    StrategySpecV3("fraktal-1", "Fraktal#1 · SIM", "Kun SIM/PAPER: 1m bekreftede mikrosving med meso/makro enighet; én Saxo-lovlig tranche, FLAT ved motsignal. Ingen LIVE-autorisasjon.", "fraktal-1-v1", True),
    StrategySpecV3("aen-core-hold", "AEn Core · MACD Hold", "AEn Core LIVE: MACD-retning med bekreftet HH/HL eller LL/LH, 5m prisstruktur og én Saxo-lovlig enhet. Ingen impulse eller pyramidering.", "aen-core-hold-v1", True),
    StrategySpecV3("aen-core-histogram", "AEn Core · Histogram", "AEn Core LIVE: MACD-histogramets endring styrer regime; bekreftet HH/HL og LL/LH åpner én enhet. Ingen impulse eller pyramidering.", "aen-core-histogram-v1", True),
    StrategySpecV3("aen-core-hysteresis", "AEn Core · Hysteresis", "AEn Core LIVE: MACD med hysterese-filter og bekreftede 5m strukturvendinger; én enhet, ingen impulse/pyramidering.", "aen-core-hysteresis-v1", True),
    StrategySpecV3("aen-core-stoch", "AEn Core · MACD+Stochastic", "AEn Core LIVE: MACD og Stoch K/D som retningsfilter for bekreftede 5m strukturvendinger; én enhet.", "aen-core-stoch-v1", True),
    StrategySpecV3("aen-core-auto", "AEn Core · Adaptive Hold", "AEn Core LIVE: deterministisk skift mellom MACD-tidsrammer med dwell/hysterese, bekreftet 5m struktur og én enhet. Ikke AI, impulse eller pyramidering.", "aen-core-auto-v1", True),
    StrategySpecV3("macd-flip", "MACD Flip · V3", "Ren MACD 12/26/9 på ferdige signallys. Ett minste Saxo-inkrement, LONG ved bullish kryss og SHORT ved bearish kryss; ellers HOLD. Ingen trailing/pyramidering. V3 lukker gammel side og bekrefter FLAT før ny side.", "macd-flip-v1", True),
    StrategySpecV3("macd", "MACD Trailing · Legacy", "Eldre MACD-impulsmotor: motsatt kryss går til FLAT, impuls skalerer innen aktiv retning. Dette er IKKE MACD Flip i SIM.", "macd-trailing-v1", True),
    StrategySpecV3("macd-stoch-v1", "MACD-Stoch v1", "MACD bestemmer retning og bygger eksponering. Motsatt Stochastic K/D-kryss lukker posisjonen; Stochastic kan ikke reversere.", "macd-stoch-v1", True),
    StrategySpecV3(
        "macd-stoch-v2", "MACD+Stoch v2",
        "Én vektet momentumscore: 70 % ATR-normalisert MACD-histogram og 30 % normalisert Stochastic K–D. To ferdige barer bekrefter nye innganger; svak score gir flat eller hold, og motsatt score lukker før mulig ny posisjon. Ingen innebygd whipsaw-filter.",
        "macd-stoch-v2", True,
    ),
    StrategySpecV3(
        "macd-stoch-v2-1", "MACD+Stoch V2.1",
        "Samme inngang og umiddelbare FLAT-utgang som V2, men ny BUILD krever at absolutt 70/30 MACD+Stoch-score øker mer enn 0,02 fra forrige ferdige candle. Én endring for kontrollert A/B mot V2; arming skjer separat.",
        "macd-stoch-v2-1", True,
    ),
    StrategySpecV3(
        "macd-stoch-v21-classic-long-flat-v1", "Classic 2.1 · LONG/FLAT",
        "Original Classic 2.1 med kun LONG/FLAT. Ingen adaptiv justering eller separat R/E-logikk. Velg 5m for kontroll mot C. Separat arming.",
        "macd-stoch-v21-classic-long-flat-v1", True),
    StrategySpecV3(
        "macd-stoch-v21-classic-short-flat-v1", "Classic 2.1 · SHORT/FLAT",
        "Original Classic 2.1 med kun SHORT/FLAT. Ingen adaptiv justering eller separat R/E-logikk. Velg 5m for kontroll mot C. Separat arming.",
        "macd-stoch-v21-classic-short-flat-v1", True),
    StrategySpecV3(
        "macd-stoch-v21-r-long-flat-v1", "MACD–Stoch 2.1 · Long/Flat R/E",
        "Uendret V2.1 MACD+Stoch på valgt inngangsperiode (S), "
        "MACD på separat utgangsperiode (E) lukker ved bearish histogram, "
        "MACD på regimeperiode (R) tillater bare LONG; FULL FLAT ved bearish "
        "eller manglende regime. Tre uavhengige, ferdiglukket-perioder. "
        "LIVE-kompatibel; krever eksplisitt tilknytning til konto.",
        "macd-stoch-v21-r-long-flat-v1", True,
    ),
    StrategySpecV3(
        "macd-stoch-v21-r-short-flat-v1", "MACD–Stoch 2.1 · Short/Flat R/E",
        "Uendret V2.1 MACD+Stoch på valgt inngangsperiode (S), "
        "MACD på separat utgangsperiode (E) lukker ved bullish histogram, "
        "MACD på regimeperiode (R) tillater bare SHORT; FULL FLAT ved bullish "
        "eller manglende regime. Tre uavhengige, ferdiglukket-perioder. "
        "LIVE-kompatibel; krever eksplisitt tilknytning til konto.",
        "macd-stoch-v21-r-short-flat-v1", True,
    ),
    StrategySpecV3(
        "macd-stoch-v21-r-long-flat-v2", "MACD–Stoch 2.1 · Long/Flat V2 · Prisexit",
        "Uendret V2.1 inngang/bygging, ferdig R-MACD-regime (anbefalt 15m), "
        "E-MACD motposisjon varsler exit, men krever faktisk ugunstig ferdiglukket "
        "1m prisbevegelse; stor prisstrukturbrudd kan lukke uten MACD-kryss. "
        "Valgfri separat 10s Impulse Exit; ingen AI eller automatisk kontoaktivering.",
        "macd-stoch-v21-r-long-flat-v2",True,
    ),
    StrategySpecV3(
        "macd-stoch-v21-r-short-flat-v2", "MACD–Stoch 2.1 · Short/Flat V2 · Prisexit",
        "Speilet V2-prisexit på SHORT/FLAT. R-MACD (anbefalt 15m) tillater SHORT, "
        "E-MACD motposisjon gir varsel; ugunstig ferdiglukket 1m-pris "
        "bekrefter FLAT. Selvstendig stort prisbrudd kan lukke tidligere. "
        "Valgfri separat 10s Impulse Exit; ingen automatisk kontoaktivering.",
        "macd-stoch-v21-r-short-flat-v2",True,
    ),
    StrategySpecV3(
        "macd-stoch-v21-r-long-flat-v3", "MACD–Stoch 2.1 · Long/Flat V3 · Hist+pris",
        "Eksperimentell R10 (kan endres): MACD-histogramets konvergens kan åpne "
        "LONG før R-kryss kun ved et sterkt bekreftet 1m-prisbrudd. "
        "E2 mot inngang kan overstyres av sterkt prisbrudd; histogram-topp "
        "pluss faktisk 1m-prisretrace kan gi tidlig FLAT. V2-prisexit beholdes. "
        "Ingen automatisk kontoaktivering eller strategisk tapsgrense.",
        "macd-stoch-v21-r-long-flat-v3",True,
    ),
    StrategySpecV3(
        "macd-stoch-v21-r-short-flat-v3", "MACD–Stoch 2.1 · Short/Flat V3 · Hist+pris",
        "Speilet V3 SHORT/FLAT: tidlig regime via avtagende motgående MACD-histogram "
        "pluss bekreftet 1m-prisbrudd. Prisbekreftet E2-utgang; tidlig FLAT ved "
        "svekkende regimehistogram og tydelig prisbrudd motsatt vei. Ingen auto-arming.",
        "macd-stoch-v21-r-short-flat-v3",True,
    ),
    StrategySpecV3(
        "macd-stoch-v2-2-flip", "MACD+Stoch V2.2 · Flip",
        "V2.1 beholdt for OPEN og BUILD, men sterk motsatt 70/30-score "
        "på én lukket candle sender straks motsatt minste-tranche-mål. "
        "Saxo V3 krever fortsatt CLOSE → CONFIRM FLAT → OPEN. "
        "Test mot V2.1 og kostnader; ingen konto byttes automatisk.",
        "macd-stoch-v2-2-flip", True,
    ),
    StrategySpecV3(
        "macd-stoch-v2-3-hybrid", "MACD+Stoch V2.3 · Hybrid 1m/15s",
        "Lukket 1m V2.1-score bestemmer retning; to lukkede ekte Saxo "
        "15s BBO-prisbarer styrer inngang, oppbygging og mikroexit. "
        "LIVE kan velges manuelt, men Saxo CLOSE/FLAT-bekreftelse, margin "
        "og kapitalkontroller er uendret.",
        "macd-stoch-v2-3-hybrid-v1", True,
    ),
    StrategySpecV3(
        "macd-stoch-rhythm-build", "MACD+Stoch · Rytmebygg v1",
        "Separat kontrolltest mot MACD+Stoch v2. Samme 70/30-score og FLAT-signal; holder høyst én enhet ved whipsaw/usikker struktur. Bygger én enhet per bekreftet 1m retning med god effektivitet og stigende/fallende høyder og bunner. LIVE-kompatibel kodebane; separat LIVE-kontoaktivering er fortsatt påkrevd.",
        "macd-stoch-rhythm-build-v1", True,
    ),
    StrategySpecV3(
        "rhythm-trend-1", "RytmeTrend#1 · R15/S5/M1",
        "15m MACD-regime bestemmer side, tre fullstendige 5m-candles bekrefter "
        "HH/HL eller LL/LH; 12 siste 1m-returer bekrefter rytmen. "
        "FLAT ved motsatt regime/struktur, minste tranche ved chop, "
        "maks 3 enheter. LIVE-klar kodebane, separat kontovalg/arming kreves.",
        "rhythm-trend-1-v1", True,
    ),
    StrategySpecV3(
        "rhythm-build-fractal", "Rytmebygg · Fraktaltempo",
        "LIVE-kompatibel pilot med egen kontogodkjenning: uendret Rytmebygg, men bruker Fraktal#1 sine "
        "bekreftede 0,05/0,15/0,35-prosentsvingninger til å velge "
        "1/2/4 minutters inn- og byggerytme. Manglende fraktal bevis "
        "hindrer ny eksponering. Exit/trim forblir øyeblikkelig.",
        "macd-stoch-rhythm-build-fractal-v1", True,
    ),
    StrategySpecV3(
        "rhythm-trend-fractal", "RytmeTrend · Fraktaltempo",
        "LIVE-kompatibel pilot med egen kontogodkjenning: R15/S5/M1-strukturen beholdes. "
        "Fraktal#1 styrer 5/10/15 minutters inngang/byggerytme, "
        "uten å forsinke full FLAT, og uten å øke maksimalt tre trancher.",
        "rhythm-trend-fractal-v1", True,
    ),
    StrategySpecV3(
        "precross-price-1m-macd2m", "PreCross#1 · MACD 2m + Pris 1m",
        "Fanger 1m prisbrudd sammen med voksende motsatt 2m MACD-histogramslope, også før MACD-krysset. Én minste Saxo-enhet, FLAT ved histogramkontraksjon, ingen direkte reversering. Krever fullstendige 1m-barer; ingen 10/30s-feed.",
        "precross-price-1m-macd2m-v1", True,
    ),
    StrategySpecV3(
        "histogram-price-1m-macd2m", "Histogram + Price · MACD 2m / Pris 1m",
        "MACD 2m histogramdivergens bestemmer impulsretning, to bekreftede 1m prislukk bekrefter inngang. FLAT når histogrammet blir parallelt/kontraherer. Én minste Saxo-enhet; ingen direkte reversering eller uverifiserte 30s-signaler.",
        "histogram-price-1m-macd2m-v1", True,
    ),
    StrategySpecV3("price-macd", "Price + MACD", "Prisstruktur kombinert med MACD."),
    StrategySpecV3("price-stoch", "Price + Stoch", "Prisstruktur kombinert med Stochastic."),
    StrategySpecV3("sfl", "SFL", "State/flow/latency-grunnstrategi; periode velges separat."),
    StrategySpecV3("macd-histogram", "MACD Histogram", "Histogramretning styrer target inventory direkte.", "macd-histogram-v1", True),
    StrategySpecV3(
        "macd-histogram-peak-flip",
        "Histogram Peak Flip · V3",
        "Når et negativt MACD-histogram begynner å stige: LONG én enhet. Når positivt histogram avtar: SHORT én enhet. Ny impuls motsatt flipper posisjonen, og tilbakeflip krever brudd over forrige histogramtopp (eller under bunn). Ingen oppbygging; bruker V3s bekreftede FLAT-før-reversering ved LIVE.",
        "macd-histogram-peak-flip-v1", True,
    ),
    StrategySpecV3(
        "macd-histogram-flip-build",
        "Histogram Flip+Build",
        "Histogram-slope flipper target direkte til minste tranche på ny side og bygger videre én tranche per ny lukket bar.",
        "macd-histogram-flip-build-v1",
        True,
    ),
    StrategySpecV3(
        "vwap-regime-histogram",
        "VWAP Regime + Histogram",
        "Eksperimentell VWAP-variant; volumgrunnlaget må vurderes per instrument.",
        "vwap-regime-histogram-v1",
        True,
    ),
    StrategySpecV3(
        "macd-regime-histogram",
        "Histogram MACD-RxSy",
        "R-periodens MACD eier retning; S-periodens histogram skalerer eksponering uten motregime-flips.",
        "macd-regime-histogram-v1",
        True,
    ),
    StrategySpecV3(
        "aen2-sticky-regime",
        "Aen#2 · Sticky Regime Rx/Sy",
        "R eier retning. S bygger med regimet; enkelt motrykk HOLD, vedvarende mottrykk + svekkende R reduserer.",
        "aen2-sticky-regime-v1",
        True,
    ),
    StrategySpecV3(
        "aen21-sticky-fast-exit",
        "Aen#2.1 · Sticky Regime Rx/Sy · Fast Exit",
        "Som Aen#2, men rått R-kryss mot eksisterende posisjon går FLAT før deadband; re-entry krever fortsatt bekreftet regime.",
        "aen21-sticky-fast-exit-v1",
        True,
    ),
)

MODIFIERS_V3 = (
    ModifierSpecV3("normalize", "Normalization", "Normaliserer signalstyrke på tvers av valgte tidsvinduer."),
    ModifierSpecV3("mtf-confirmation", "MTF Confirmation", "Bruker høyere/lavere tidsperioder som kontekst uten å endre grunnstrategiens identitet."),
    ModifierSpecV3("impulse", "Impulse Detector", "Forsterker eller demper target ved endring i momentum."),
    ModifierSpecV3("reversal", "Reversal Detector", "Reduserer eller reverserer target ved bekreftet regimeskifte."),
    ModifierSpecV3("take-profit", "Take Profit", "Beskytter opparbeidet gevinst og kan sende target mot FLAT."),
    ModifierSpecV3("reset-on-loss", "Reset on Loss", "Går umiddelbart FLAT når eksisterende posisjons åpne P/L blir negativ; strategien kan deretter bygge opp på nytt."),
    ModifierSpecV3("ai-loss-manager", "AI Loss Manager · LIVE", "AI vurderer vedvarende tap med Saxo-P/L, MACD, Stochastic og pris; HOLD, REDUCE eller FLAT kan styre eksisterende posisjon. AI kan aldri åpne, øke eller snu til motsatt side; REVERSE blir først FLAT. 15–180s utløsertid i inspeksjonspanelet."),
    ModifierSpecV3("impulse-exit", "Impulse Exit · 10s LIVE", "Når ekte Saxo BBO får et statistisk uvanlig motrykk på 10 sek: be om FLAT, lås OPEN/ADD under pause, gjenoppta etter roligere marked. Ordre går gjennom vanlig V3 sikkerhetskjede."),
    ModifierSpecV3("account-loss-lock", "Account Loss Lock · LIVE", "Saxo TotalValue fra eksakt konto: ved 5/8 % drawdown blokkeres nye bygg, ved 10 % går target FLAT og blir låst inntil manuell gjenaktivering. Ikke korrigert for innskudd/uttak, ikke garantert maks tap."),
    ModifierSpecV3("volatility-pause", "Volatility Pause", "Paus nye innganger og pyramidering ved høy 1m-volatilitet (12 vs. 60 minutters returns). Reduksjon/exit tillatt."),
    ModifierSpecV3("whipsaw", "Whipsaw Detector", "LIVE-sikkerhetsfilter: stopper nye posisjoner og oppbygging når siste 12 ferdige 1m-barer er hakkete. Utgang og reduksjon er fortsatt tillatt. Krever egen eksplisitt LIVE-godkjenning pr. instans."),
    ModifierSpecV3("regime", "Regime Detector", "Klassifiserer markedsregime for adaptive valg."),
)

TIMEFRAMES_V3 = ("1m", "2m", "5m", "10m", "15m", "30m", "1h", "Adaptiv")
CONTROL_MODES_V3 = ("Manuell", "Sim-Adapt", "Overseer", "God Mode")

# Canonical LIVE capability contract. Items may exist in the V3 product/catalog
# before they have a validated production runtime. LIVE must never silently
# ignore a configured setting.
FIXED_TIMEFRAME_MINUTES_V3 = {
    "1m": 1, "2m": 2, "5m": 5, "10m": 10, "15m": 15, "30m": 30, "1h": 60,
}
LIVE_TIMEFRAMES_V3 = tuple(FIXED_TIMEFRAME_MINUTES_V3)
PRICETREND_RESEARCH_CATALOG_KEYS_V3=frozenset({"pricetrend-1","sma-9-21-baseline"})
FRAKTAL1_CATALOG_KEYS_V3 = frozenset({"fraktal-1"})
TICK_SHADOW_LIVE_CATALOG_KEYS_V3=frozenset({
    "hunter-tick-v1","rabid-dog-tick-v1",
    "impulse-catcher-long-v1","impulse-catcher-short-v1",
    "impulse-catcher-long-v1-1","impulse-catcher-short-v1-1",
    "impulse-catcher-long-v1-2","impulse-catcher-short-v1-2",
    "impulse-catcher-long-v1-3","impulse-catcher-short-v1-3",
    "impulse-catcher-long-v1-4","impulse-catcher-short-v1-4"})
IMPULSE_CATCHER_CATALOG_KEYS_V3=frozenset({
    "impulse-catcher-long-v1","impulse-catcher-short-v1",
    "impulse-catcher-long-v1-1","impulse-catcher-short-v1-1",
    "impulse-catcher-long-v1-2","impulse-catcher-short-v1-2",
    "impulse-catcher-long-v1-3","impulse-catcher-short-v1-3",
    "impulse-catcher-long-v1-4","impulse-catcher-short-v1-4"})
HYBRID_15S_CATALOG_KEYS_V3=frozenset({"macd-stoch-v2-3-hybrid"})
HYPER_CHASE_10S_CATALOG_KEYS_V3=frozenset({
    "hyper-chase-10s-fast","hyper-chase-10s-filtered",
})
PRICE_MACD_1M_KEYS_V3 = frozenset({
    "precross-price-1m-macd2m","histogram-price-1m-macd2m",
})
FRACTAL_RHYTHM_CATALOG_KEYS_V3 = frozenset({
    "rhythm-build-fractal","rhythm-trend-fractal"
})
AEN_CORE_CATALOG_KEYS_V3 = frozenset({
    "aen-core-hold", "aen-core-histogram", "aen-core-hysteresis",
    "aen-core-stoch", "aen-core-auto",
})
AEN_CORE_TIMEFRAMES_V3 = ("1m", "2m", "5m", "10m", "15m", "30m")
REGIME_TIMEFRAMES_V3 = LIVE_TIMEFRAMES_V3
SPLIT_CLOCK_STRATEGIES_V3 = (
    "macd-stoch-v21-r-long-flat-v1", "macd-stoch-v21-r-short-flat-v1",
    "macd-stoch-v21-r-long-flat-v2", "macd-stoch-v21-r-short-flat-v2",
    "macd-stoch-v21-r-long-flat-v3", "macd-stoch-v21-r-short-flat-v3",
)
REGIME_STRATEGIES_V3 = SPLIT_CLOCK_STRATEGIES_V3 + ("macd-regime-histogram", "aen2-sticky-regime", "aen21-sticky-fast-exit", "rhythm-trend-1", "rhythm-trend-fractal")
LIVE_CONTROL_MODES_V3 = ("Manuell",)
LIVE_MODIFIERS_V3 = ("reset-on-loss", "whipsaw", "volatility-pause", "ai-loss-manager", "impulse-exit", "account-loss-lock")
SIM_TIMEFRAMES_V3 = tuple(FIXED_TIMEFRAME_MINUTES_V3)
SIM_CONTROL_MODES_V3 = ("Manuell",)
SIM_MODIFIERS_V3: tuple[str, ...] = ()


def fixed_timeframe_minutes_v3(timeframe: str) -> int:
    label = str(timeframe or "").strip()
    try:
        return FIXED_TIMEFRAME_MINUTES_V3[label]
    except KeyError as exc:
        raise ValueError(f"unsupported fixed V3 timeframe: {label or '<empty>'}") from exc


def live_config_issues_v3(
    *,
    strategy_key: str,
    timeframe: str,
    control_mode: str,
    modifiers: tuple[str, ...] | list[str],
    regime_timeframe: str = "15m",
    exit_timeframe: str = "2m",
) -> tuple[str, ...]:
    issues: list[str] = []
    try:
        spec = strategy_v3(strategy_key)
    except StopIteration:
        return (f"unknown strategy {strategy_key}",)
    if not spec.runtime_ready or not spec.runtime_key:
        issues.append(f"strategy {strategy_key} is not LIVE runtime-ready")
    if timeframe not in LIVE_TIMEFRAMES_V3:
        issues.append(f"timeframe {timeframe} is not LIVE runtime-ready")
    if strategy_key in PRICETREND_RESEARCH_CATALOG_KEYS_V3:
        issues.append("PriceTrend/SMA-benchmark kun SIM/PAPER; ingen LIVE-rute")
    if strategy_key in FRAKTAL1_CATALOG_KEYS_V3:
        issues.append("Fraktal#1 er kun SIM/PAPER; LIVE er sperret")
    if strategy_key in PRICETREND_RESEARCH_CATALOG_KEYS_V3 and timeframe != "2m":
        issues.append("PriceTrend og SMA-benchmark krever ferdiglukket 2m signal")
    if strategy_key in TICK_SHADOW_LIVE_CATALOG_KEYS_V3 and timeframe != "1m":
        issues.append("Tick strategies require 1m UI and genuine Saxo 1s BBO")
    if strategy_key in IMPULSE_CATCHER_CATALOG_KEYS_V3:
        extra=set(modifiers)-{"account-loss-lock"}
        if extra:
            issues.append("Impulse Catcher is an isolated baseline; remove unrelated modifiers: "
                          +", ".join(sorted(extra)))
    if strategy_key in HYBRID_15S_CATALOG_KEYS_V3 and timeframe != "1m":
        issues.append("Hybrid V2.3 requires 1m macro plus genuine Saxo 15s BBO decision clock")
    if strategy_key in HYPER_CHASE_10S_CATALOG_KEYS_V3 and timeframe != "1m":
        issues.append("HyperChase 10s requires 1m selection for V3 UI; signal reads genuine 1s BBO")
    if strategy_key in PRICE_MACD_1M_KEYS_V3 and timeframe != "1m":
        issues.append("PreCross/Histogram+Price krever 1m prissignal og ferdiglukkede 2m MACD")
    if strategy_key in FRAKTAL1_CATALOG_KEYS_V3 and timeframe != "1m":
        issues.append("Fraktal#1 krever 1m ferdiglukkede signaler")
    if strategy_key in FRAKTAL1_CATALOG_KEYS_V3 and timeframe != "1m":
        issues.append("Fraktal#1 krever 1m ferdiglukkede signaler")
    if strategy_key in SPLIT_CLOCK_STRATEGIES_V3:
        if timeframe not in LIVE_TIMEFRAMES_V3:
            issues.append("Split V2.1 krever en ferdiglukket inngangsperiode")
        if exit_timeframe not in LIVE_TIMEFRAMES_V3:
            issues.append("Split V2.1 krever en ferdiglukket utgangsperiode")
    if strategy_key == "macd-stoch-rhythm-build" and timeframe != "1m":
        issues.append("Rytmebygg v1 krever ferdiglukkede 1m-signaler")
    if strategy_key in ("rhythm-build-fractal","rhythm-trend-fractal") and timeframe != "1m":
        issues.append("Fraktaltempo krever ferdiglukkede 1m-signaler")
    if strategy_key in ("rhythm-trend-1","rhythm-trend-fractal"):
        if timeframe != "1m":
            issues.append("RytmeTrend#1 krever ferdiglukkede 1m-signaler")
        if regime_timeframe != "15m":
            issues.append("RytmeTrend#1 krever 15m makroregime")
    if strategy_key in AEN_CORE_CATALOG_KEYS_V3 and timeframe not in AEN_CORE_TIMEFRAMES_V3:
        issues.append("AEn Core supports only fixed 1/2/5/10/15/30m signal periods")
    if strategy_key in REGIME_STRATEGIES_V3 and regime_timeframe not in REGIME_TIMEFRAMES_V3:
        issues.append(f"regime timeframe {regime_timeframe} is not LIVE runtime-ready")
    if control_mode not in LIVE_CONTROL_MODES_V3:
        issues.append(f"control mode {control_mode} is not LIVE runtime-ready")
    unsupported = tuple(item for item in modifiers if item not in LIVE_MODIFIERS_V3)
    if unsupported:
        issues.append("modifiers not LIVE runtime-ready: " + ", ".join(unsupported))
    return tuple(issues)


def sim_config_issues_v3(
    *,
    strategy_key: str,
    timeframe: str,
    control_mode: str,
    modifiers: tuple[str, ...] | list[str],
    regime_timeframe: str = "15m",
    exit_timeframe: str = "2m",
) -> tuple[str, ...]:
    issues: list[str] = []
    try:
        spec = strategy_v3(strategy_key)
    except StopIteration:
        return (f"unknown strategy {strategy_key}",)
    if not spec.runtime_ready or not spec.runtime_key:
        issues.append(f"strategy {strategy_key} is not SIM runtime-ready")
    if timeframe not in SIM_TIMEFRAMES_V3:
        issues.append(f"timeframe {timeframe} is not SIM runtime-ready")
    if strategy_key in PRICETREND_RESEARCH_CATALOG_KEYS_V3 and timeframe != "2m":
        issues.append("PriceTrend og SMA-benchmark krever ferdiglukket 2m signal")
    if strategy_key in TICK_SHADOW_LIVE_CATALOG_KEYS_V3:
        issues.append("Tick-only PAPER required; cannot replay minute OHLC")
    if strategy_key in HYBRID_15S_CATALOG_KEYS_V3:
        issues.append("V2.3 Hybrid 15s SIM needs the separate real-quote BBO lab")
    if strategy_key in HYPER_CHASE_10S_CATALOG_KEYS_V3:
        issues.append("HyperChase 10s V3 SIM uses the separate prospective 1s PAPER lab, not a 1m bar replay")
    if strategy_key in PRICE_MACD_1M_KEYS_V3 and timeframe != "1m":
        issues.append("PreCross/Histogram+Price krever 1m prissignal og ferdiglukkede 2m MACD")
    if strategy_key in SPLIT_CLOCK_STRATEGIES_V3:
        if timeframe not in SIM_TIMEFRAMES_V3 or exit_timeframe not in SIM_TIMEFRAMES_V3:
            issues.append("Split V2.1 krever gyldige inngangs- og utgangsperioder")
    if strategy_key == "macd-stoch-rhythm-build" and timeframe != "1m":
        issues.append("Rytmebygg v1 krever ferdiglukkede 1m-signaler")
    if strategy_key in ("rhythm-build-fractal","rhythm-trend-fractal") and timeframe != "1m":
        issues.append("Fraktaltempo krever ferdiglukkede 1m-signaler")
    if strategy_key in ("rhythm-trend-1","rhythm-trend-fractal"):
        if timeframe != "1m":
            issues.append("RytmeTrend#1 krever ferdiglukkede 1m-signaler")
        if regime_timeframe != "15m":
            issues.append("RytmeTrend#1 krever 15m makroregime")
    if strategy_key in AEN_CORE_CATALOG_KEYS_V3 and timeframe not in AEN_CORE_TIMEFRAMES_V3:
        issues.append("AEn Core supports only fixed 1/2/5/10/15/30m signal periods")
    if strategy_key in REGIME_STRATEGIES_V3 and regime_timeframe not in REGIME_TIMEFRAMES_V3:
        issues.append(f"regime timeframe {regime_timeframe} is not SIM runtime-ready")
    if control_mode not in SIM_CONTROL_MODES_V3:
        issues.append(f"control mode {control_mode} is not SIM runtime-ready")
    unsupported = tuple(item for item in modifiers if item not in SIM_MODIFIERS_V3)
    if unsupported:
        issues.append("modifiers not SIM runtime-ready: " + ", ".join(unsupported))
    return tuple(issues)


def strategy_v3(key: str) -> StrategySpecV3:
    return next(item for item in STRATEGIES_V3 if item.key == key)


def strategy_display_label_v3(
    strategy_key: str,
    timeframe: str,
    regime_timeframe: str = "15m",
    exit_timeframe: str = "2m",
) -> str:
    """Human-facing label for the *persisted* V3 strategy configuration."""
    spec = strategy_v3(str(strategy_key))
    if spec.key in SPLIT_CLOCK_STRATEGIES_V3:
        return f"{spec.label} · IN {timeframe} / UT {exit_timeframe} / R {regime_timeframe}"
    if spec.key == "macd-regime-histogram":
        return f"Histogram MACD-R{regime_timeframe}S{timeframe}"
    if spec.key == "aen2-sticky-regime":
        return f"Aen#2 · Sticky R{regime_timeframe}/S{timeframe}"
    if spec.key == "aen21-sticky-fast-exit":
        return f"Aen#2.1 · Sticky R{regime_timeframe}/S{timeframe} · Fast Exit"
    return f"{spec.label} · {timeframe}"


def modifier_v3(key: str) -> ModifierSpecV3:
    return next(item for item in MODIFIERS_V3 if item.key == key)


@dataclass(frozen=True, slots=True)
class LegacyMigrationV3:
    strategy_key: str
    timeframe: str
    modifiers: tuple[str, ...] = ()


# Never silently migrate old MACD Flip controls to 'macd' (Trailing). The
# policies are not semantically equivalent. Those identifiers remain Legacy.
LEGACY_V2_TO_V3: dict[str, LegacyMigrationV3] = {
    "family-macd-v1": LegacyMigrationV3("macd", "30m"),
    "macd-a-v1": LegacyMigrationV3("macd", "Adaptiv"),
    "macd-norm-v1": LegacyMigrationV3("macd", "5m", ("normalize",)),
    "macd-norm-manager-v1": LegacyMigrationV3("macd", "5m", ("normalize", "reversal", "take-profit")),
    "family-price-macd-v1": LegacyMigrationV3("price-macd", "5m"),
    "price-stoch-half-parade-v1": LegacyMigrationV3("price-stoch", "5m"),
    "sfl-1m-v1": LegacyMigrationV3("sfl", "1m"),
    "sfl-2m-v1": LegacyMigrationV3("sfl", "2m"),
    "sfl-5m-v1": LegacyMigrationV3("sfl", "5m"),
    "sfl-10m-v1": LegacyMigrationV3("sfl", "10m"),
}


def migrate_legacy_strategy_v3(strategy_key: str) -> LegacyMigrationV3 | None:
    return LEGACY_V2_TO_V3.get(str(strategy_key))
