from amo_core.capability_router import (
    CapabilityRouter,
    detect_capabilities,
    needs_memory_recall,
    needs_weather_context,
)


def test_ordinary_chat_does_not_wake_domain_agents():
    assert detect_capabilities("今天有点累，想早点睡") == frozenset()


def test_medical_is_triggered_by_actual_symptoms():
    assert "medical" in detect_capabilities("我今天头疼还有点低烧")


def test_finance_is_triggered_by_stock_topics_only():
    assert "finance" in detect_capabilities("看看今天股票持仓和盈亏")
    assert "investment" in detect_capabilities("看看今天股票持仓和盈亏")
    assert "finance" not in detect_capabilities("我买了一杯咖啡")


def test_salary_questions_do_not_inject_stock_positions():
    caps = detect_capabilities("这个月工资到账了吗")
    assert "finance" in caps
    assert "investment" not in caps


def test_stock_terms_trigger_detailed_investment_context():
    for text in ("今天股价怎么样", "我的期货仓位", "股票止损", "加仓还是减仓"):
        assert "investment" in detect_capabilities(text)


def test_memory_is_read_only_for_recollection_requests():
    assert not needs_memory_recall("今天吃什么")
    assert needs_memory_recall("你还记得我上次说过什么吗")


def test_weather_context_is_intent_gated():
    assert not needs_weather_context("今天想出去走走")
    assert needs_weather_context("明天会下雨吗")


def test_router_silently_ignores_unregistered_capabilities():
    router = CapabilityRouter()
    assert router.submit("medical", "session-1", query="头疼") is None
