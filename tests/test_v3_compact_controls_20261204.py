from pathlib import Path

def test_v3_daily_controls_are_compact_and_keep_separate_safety_authorities():
    source=Path("autotrader_v3_instance_controls_ui_v1.py").read_text()
    for obsolete in ("preset-fast-exit-10-30","avoid-loss-readonly","Forsøksoppsett:",
                     "AEn Core: fem valgbare","MACD Flip · V3 er separat",
                     "Vis historisk filtertest og Phase Resonance","phase-forward-visible"):
        assert obsolete not in source
    assert "Filtre · PAPER" in source
    assert "render_v3_historical_effect(instance,config" in source
    assert "render_v3_phase_paper(instance,config" in source
    assert "Inngangspause · LIVE" in source
    assert "set_trade_filter_v1(instance_id=trader_id" in source
    assert "set_live_enabled_v3(trader_id,False" in source
    assert "reset_instance_safely_v3(instance_id=trader_id)" in source
    assert "reset_account_loss_lock_v3(" in source
    assert "Bruk på denne instansen" in source
    assert "place_order(" not in source


def test_controls_grouped_and_order_warning_not_hidden():
    source=Path("autotrader_v3_instance_controls_ui_v1.py").read_text()
    markers=("**Strategi og kapital**","'Kontrollmodus'","'Budsjett (NOK)'",
             "**Filtre og modifikatorer**","label='Regimefilter'",
             "for item in other_modifiers:","if 'whipsaw' in config.modifiers:",
             "'Bruk på denne instansen'","**Handelsstyring · LIVE**",
             "if recovery_pending:","Inngangspause · LIVE",
             "Slå LIVE av · behold posisjon","Slå LIVE på","**Filteranalyse · PAPER**",
             "render_v3_forward_effect(instance,config)","st.expander('Vedlikehold'",
             "'Kontroller Saxo / frigi ordrelås'","'Fjern fra AutoTrader'")
    indices=[source.index(m) for m in markers]
    assert indices==sorted(indices)
    # The pause action must not overwrite the config used by LIVE activation.
    assert "mode=pause_mode" in source
    assert "desired='GO'" not in source
