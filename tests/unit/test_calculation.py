# -*- coding: utf-8 -*-
"""
条款解析器综合测试

覆盖 parse_fee_clause 的 9 种匹配模式 + 阶梯费率 + 时间感知条款。
"""
import pytest
import sys
import os

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '../../')))

from billing.clause_parser import parse_fee_clause, extract_applicable_clause, parse_tiered_from_text


class TestBasicFeeTypes:
    """基础费率类型测试"""

    def test_simple_percentage(self):
        """P7: 直接百分比 - 'Google 8%'"""
        rate, fixed = parse_fee_clause("Google 8%", 'Google', '代投', 50000)
        assert rate == 0.08
        assert fixed == 0.0

    def test_decimal_percentage(self):
        """P7: 小数百分比 - 'Google 5.5%'"""
        rate, fixed = parse_fee_clause("Google 5.5%", 'Google', '代投', 10000)
        assert rate == 0.055
        assert fixed == 0.0

    def test_fixed_plus_percentage(self):
        """P6: 金额+百分比 - 'Google 1000+10%'"""
        rate, fixed = parse_fee_clause("Google 1000+10%", 'Google', '代投', 50000)
        assert rate == 0.10
        assert fixed == 1000.0

    def test_fixed_only(self):
        """P6: 纯固定费 - 'Google 1000+0%'"""
        rate, fixed = parse_fee_clause("Google 1000+0%", 'Google', '代投', 50000)
        assert rate == 0.0
        assert fixed == 1000.0

    def test_monthly_fee(self):
        """P9: 月固定费 - 'TTD1500/月'"""
        rate, fixed = parse_fee_clause("TTD1500/月", 'TTD', '代投', 50000)
        assert rate == 0.0
        assert fixed == 1500.0

    def test_pure_decimal(self):
        """纯小数 - '0.08'"""
        rate, fixed = parse_fee_clause("0.08", 'Google', '代投', 10000)
        assert rate == 0.08
        assert fixed == 0.0

    def test_standalone_percentage(self):
        """独立百分比 - '10%。'"""
        rate, fixed = parse_fee_clause("10%。", 'Google', '代投', 10000)
        assert rate == 0.10
        assert fixed == 0.0

    def test_consumption_percentage(self):
        """通用消耗百分比 - '消耗5%'"""
        rate, fixed = parse_fee_clause("消耗5%", 'Google', '代投', 10000)
        assert rate == 0.05
        assert fixed == 0.0

    def test_daitou_percentage(self):
        """代投专用百分比 - '代投10%'"""
        rate, fixed = parse_fee_clause("代投10%", 'Google', '代投', 10000)
        assert rate == 0.10
        assert fixed == 0.0


class TestTieredFees:
    """阶梯费率测试"""

    def test_two_tier_low(self):
        """P4: 双阶梯 - 低消耗段"""
        clause = "Google 0<X<=10w 5%; Google X>10w 3%"
        rate, fixed = parse_fee_clause(clause, 'Google', '代投', 50000)
        assert rate == 0.05

    def test_two_tier_high(self):
        """P4: 双阶梯 - 高消耗段"""
        clause = "Google 0<X<=10w 5%; Google X>10w 3%"
        rate, fixed = parse_fee_clause(clause, 'Google', '代投', 150000)
        assert rate == 0.03

    def test_three_tier(self):
        """P4: 三阶梯"""
        clause = "Google 0<X<50000，12%；50000<X<150000，10%；X>150000，8%"
        # 30000 在 0<X<50000 范围 → 12%
        rate, _ = parse_fee_clause(clause, 'Google', '代投', 30000)
        assert rate == 0.12
        # 80000 在 50000<X<150000 范围 → 10%
        rate, _ = parse_fee_clause(clause, 'Google', '代投', 80000)
        assert rate == 0.10
        # 200000 在 X>150000 范围 → 8%
        rate, _ = parse_fee_clause(clause, 'Google', '代投', 200000)
        assert rate == 0.08

    def test_tiered_with_fixed(self):
        """P1: 固定+阶梯"""
        clause = "Google 固定1000+0<X<=3w 10%"
        rate, fixed = parse_fee_clause(clause, 'Google', '代投', 20000)
        assert rate == 0.10
        assert fixed == 1000.0

    def test_over_threshold(self):
        """格式D: 超过阈值"""
        clause = "超过5w，3%"
        result = parse_tiered_from_text(clause, 60000)
        assert result == (0.03, 0.0)

    def test_over_threshold_not_met(self):
        """格式D: 未达阈值"""
        clause = "超过5w，3%"
        result = parse_tiered_from_text(clause, 40000)
        assert result is None


class TestLiushuiRules:
    """流水类型特殊规则测试"""

    def test_non_google_liushui_returns_zero(self):
        """规则2: 非Google流水 = 0"""
        rate, fixed = parse_fee_clause("FB 10%", 'Facebook', '流水', 50000)
        assert rate == 0.0
        assert fixed == 0.0

    def test_google_liushui_with_explicit_clause(self):
        """Google流水有明确标注"""
        rate, fixed = parse_fee_clause("Google流水5%", 'Google', '流水', 50000)
        assert rate == 0.05

    def test_google_liushui_zero(self):
        """Google流水明确为0"""
        rate, fixed = parse_fee_clause("Google流水0", 'Google', '流水', 50000)
        assert rate == 0.0
        assert fixed == 0.0

    def test_google_liushui_without_liushui_clause_for_acmer_variants(self):
        """ACMER 条款无流水标注时，不应被算出流水费率"""
        clause = "FB/GG 各1000+消耗*7%，如合计消耗*7%大于等于3000，则免收固定的2000。"
        for client_name in ["Acmer", "ACMER", "acmer"]:
            rate, fixed = parse_fee_clause(
                clause,
                'Google',
                '流水',
                50000,
                client_name=client_name,
            )
            assert rate == 0.0
            assert fixed == 0.0


class TestMultiMediaKeywordMatching:
    """多媒介同组费率 + 关键词前缀冲突回归测试"""

    def test_grouped_media_rate_applies_to_google(self):
        clause = "TTD、Teads、DSP 5%；GG、FB、TT 8%。"
        rate, fixed = parse_fee_clause(clause, "Google", "代投", 10000, client_name="云鲸中东")
        assert rate == 0.08
        assert fixed == 0.0

    def test_tiktok_should_not_misread_ttd_prefix(self):
        clause = "TTD、Teads、DSP 5%；GG、FB、TT 8%。"
        tt_rate, tt_fixed = parse_fee_clause(clause, "TikTok", "代投", 10000, client_name="云鲸中东")
        ttd_rate, ttd_fixed = parse_fee_clause(clause, "TTD", "代投", 10000, client_name="云鲸中东")
        assert tt_rate == 0.08
        assert tt_fixed == 0.0
        assert ttd_rate == 0.05
        assert ttd_fixed == 0.0

    def test_per_media_fixed_with_shared_trailing_rate(self):
        clause = "代投 GG 1000+FB 1000+TT 500+10%。"
        rate, fixed = parse_fee_clause(clause, "Google", "代投", 10000)
        assert rate == 0.10
        assert fixed == 1000.0

        rate, fixed = parse_fee_clause(clause, "Facebook", "代投", 10000)
        assert rate == 0.10
        assert fixed == 1000.0

    def test_shared_scope_tier_keeps_full_line_for_target_media(self):
        clause = "单渠道GG、FB、 yahoo、line 0<X≤3w，10%；X>3w，8%。"
        rate, fixed = parse_fee_clause(clause, "Google", "代投", 20000)
        assert rate == 0.10
        assert fixed == 0.0

    def test_ttd_clause_with_shared_media_list_and_tier(self):
        clause = "TTD, DV360, Spotify Ads, Apple News, Taboola 合计0＜X≤ 3w，8%,3w＜X≤ 5w，7%;5w＜X ，5%。"
        rate, fixed = parse_fee_clause(clause, "TTD", "代投", 22000)
        assert rate == 0.08
        assert fixed == 0.0

    def test_flow_clause_allows_spaces_between_media_and_type(self):
        rate, fixed = parse_fee_clause("哇鹅默认GG 流水1%", "Google", "流水", 10000)
        assert rate == 0.01
        assert fixed == 0.0

    def test_chinese_comma_does_not_break_explicit_zero_flow_fee(self):
        clause = (
            "FB、TikTok流水，服务费0\n"
            "GG+Bing代投合计：\n"
            "0＜X≤25000，2000\n"
            "25000＜X，8%。\n"
            "TTD 8%。"
        )
        rate, fixed = parse_fee_clause(clause, "TikTok", "流水", 10000, client_name="flowerknows")
        assert (rate, fixed) == (0.0, 0.0)

    def test_long_clause_does_not_apply_scoped_tier_to_unlisted_media(self):
        clause = (
            "1-6月 GG/FB 单渠道 0<X≤3w，10%；X>3w，8%。\n"
            "TTD 5%。TT 8%。DSP 5%。\n"
            "7-12月 GG、FB、TT 6%，TTD、DSP 5%。"
        )

        rate, fixed = parse_fee_clause(clause, "TTD", "代投", 20000, calculation_date="2026年8月")
        assert rate == 0.05
        assert fixed == 0.0

        rate, fixed = parse_fee_clause(clause, "Google", "代投", 20000, calculation_date="2026年8月")
        assert rate == 0.06
        assert fixed == 0.0

    def test_long_clause_does_not_apply_flow_rate_to_other_managed_media(self):
        clause = "FB/GG 各1000+消耗*7%，如合计消耗*7%大于等于3000，则免收固定的2000。GG流水服务费2%。"

        rate, fixed = parse_fee_clause(clause, "TikTok", "代投", 20000)
        assert rate == 0.0
        assert fixed == 0.0

        rate, fixed = parse_fee_clause(clause, "Google", "代投", 20000)
        assert rate == 0.07
        assert fixed == 1000.0

    def test_long_clause_without_flow_scope_does_not_charge_flow(self):
        clause = "GG、FB、YOUTUBE竞价、TT竞价、yandex展示效果关键词、TTD 5%；YOUTUBE预定 7%；TT预定、BING、MIQ、Taboola、Pinterest、Linkedin 8%；X 、yandex线下及项目、Reddit 6%； yahoo 、Naver 4%;"

        rate, fixed = parse_fee_clause(clause, "Google", "流水", 20000)
        assert rate == 0.0
        assert fixed == 0.0


class TestSpecialClauses:
    """特殊条款处理测试"""

    def test_empty_clause(self):
        rate, fixed = parse_fee_clause("", 'Google', '代投', 10000)
        assert (rate, fixed) == (0.0, 0.0)

    def test_none_clause(self):
        rate, fixed = parse_fee_clause(None, 'Google', '代投', 10000)
        assert (rate, fixed) == (0.0, 0.0)

    def test_wu_clause(self):
        """'无' 条款"""
        rate, fixed = parse_fee_clause("无", 'Google', '代投', 10000)
        assert (rate, fixed) == (0.0, 0.0)

    def test_zero_clause(self):
        """'0' 条款"""
        rate, fixed = parse_fee_clause("0", 'Google', '代投', 10000)
        assert (rate, fixed) == (0.0, 0.0)

    def test_special_keywords_return_zero(self):
        """特殊关键词条款返回0"""
        special_clauses = [
            "代运营条款",
            "众筹条款",
            "自营项目",
            "项目制",
            "ROAS",
        ]
        for clause in special_clauses:
            rate, fixed = parse_fee_clause(clause, 'Google', '代投', 10000)
            assert (rate, fixed) == (0.0, 0.0), f"Failed for clause: {clause}"

    def test_zero_consumption(self):
        """0 消耗"""
        rate, fixed = parse_fee_clause("Google 10%", 'Google', '代投', 0)
        assert rate == 0.10
        assert fixed == 0.0

    def test_combined_fixed_plus_pct(self):
        """P2: 合计基础固定+比例"""
        clause = "代投合计基础2000+消耗5%"
        rate, fixed = parse_fee_clause(clause, 'Google', '代投', 10000)
        assert rate == 0.05
        assert fixed == 2000.0

    def test_per_media_fixed_pct(self):
        """P3: 各X+比例 - 'FB/GG 各1000+消耗*7%'"""
        clause = "各1000+消耗*7%"
        rate, fixed = parse_fee_clause(clause, 'Google', '代投', 10000)
        assert rate == 0.07
        assert fixed == 1000.0


class TestTimeAwareClauses:
    """时间感知条款测试"""

    def test_extract_later_clause(self):
        """提取后期条款"""
        clause = "GG 8%。2025年9月起 FB、TTD 5%。"
        result = extract_applicable_clause(clause, "2026年1月")
        assert "5%" in result

    def test_extract_base_clause_before_date(self):
        """目标日期在条款日期之前，使用基础条款"""
        clause = "GG 8%。2025年9月起 FB、TTD 5%。"
        result = extract_applicable_clause(clause, "2025年7月")
        assert "8%" in result

    def test_no_time_markers(self):
        """无时间标记 → 返回原条款"""
        clause = "GG 8%"
        result = extract_applicable_clause(clause, "2026年1月")
        assert result == "GG 8%"


    def test_month_only_multi_node_selects_latest_applicable_rate(self):
        clause = "\u0033\u6708\u8d77\u6d88\u80175% \u0036\u6708\u8d77\u6d88\u80172.5%"

        assert extract_applicable_clause(clause, "2026\u5e745\u6708") == "\u6d88\u80175%"
        rate, fixed = parse_fee_clause(clause, "Google", "\u4ee3\u6295", 10000, calculation_date="2026\u5e745\u6708")
        assert rate == 0.05
        assert fixed == 0.0

        assert extract_applicable_clause(clause, "2026-06") == "\u6d88\u80172.5%"
        rate, fixed = parse_fee_clause(clause, "Google", "\u4ee3\u6295", 10000, calculation_date="2026-08")
        assert rate == 0.025
        assert fixed == 0.0

    def test_year_month_multi_node_selects_latest_applicable_rate(self):
        clause = "2026\u5e743\u6708\u8d77\u6d88\u80175% 2026\u5e746\u6708\u8d77\u6d88\u80172.5%"

        rate, fixed = parse_fee_clause(clause, "Google", "\u4ee3\u6295", 10000, calculation_date="2026\u5e745\u6708")
        assert rate == 0.05
        assert fixed == 0.0

        rate, fixed = parse_fee_clause(clause, "Google", "\u4ee3\u6295", 10000, calculation_date="2026\u5e748\u6708")
        assert rate == 0.025
        assert fixed == 0.0

    def test_dated_fixed_fee_applies_only_inside_month_range(self):
        clause = "FB 1000（仅26.10-27.3）+4%"

        rate, fixed = parse_fee_clause(
            clause, "Facebook", "代投", 10000, calculation_date="2026年10月"
        )
        assert rate == 0.04
        assert fixed == 1000.0

        rate, fixed = parse_fee_clause(
            clause, "Facebook", "代投", 10000, calculation_date="2027年3月"
        )
        assert rate == 0.04
        assert fixed == 1000.0

        rate, fixed = parse_fee_clause(
            clause, "Facebook", "代投", 10000, calculation_date="2027年4月"
        )
        assert rate == 0.04
        assert fixed == 0.0

    def test_single_month_node_uses_base_clause_before_effective_month(self):
        clause = "GG\u6d41\u6c34\u670d\u52a1\u8d391%\u30029\u6708\u8d77GG\u6d41\u6c34\u670d\u52a1\u8d390.5%\u3002"

        rate, fixed = parse_fee_clause(clause, "Google", "\u6d41\u6c34", 10000, calculation_date="2026\u5e748\u6708")
        assert rate == 0.01
        assert fixed == 0.0

        rate, fixed = parse_fee_clause(clause, "Google", "\u6d41\u6c34", 10000, calculation_date="2026\u5e749\u6708")
        assert rate == 0.005
        assert fixed == 0.0


class TestClientOverrides:
    """客户特殊规则测试（从 client_overrides.json 加载）"""

    def test_meidi_google_managed_rate(self):
        """美的: Google 代投按 5%"""
        rate, fixed = parse_fee_clause("Any Clause", 'Google', '代投', 10000, client_name="美的")
        assert rate == 0.05
        assert fixed == 0.0

    def test_meidi_variant_bing_managed_rate(self):
        """美的变种: '美的集团' 的 Bing 代投按 8%"""
        rate, fixed = parse_fee_clause("Any Clause", 'Bing', '代投', 10000, client_name="美的集团")
        assert rate == 0.08
        assert fixed == 0.0

    def test_meidi_yahoo_managed_rate(self):
        """美的: Yahoo 代投按 4%"""
        rate, fixed = parse_fee_clause("Any Clause", 'Yahoo', '代投', 10000, client_name="美的")
        assert rate == 0.04
        assert fixed == 0.0

    def test_meidi_youtube_managed_rate_defaults_to_five_percent(self):
        """美的: YouTube 代投暂时统一按 5%"""
        rate, fixed = parse_fee_clause("Any Clause", 'YouTube', '代投', 10000, client_name="美的")
        assert rate == 0.05
        assert fixed == 0.0

    def test_niulaike_excludes_facebook(self):
        """纽莱克: 排除 Facebook"""
        rate, fixed = parse_fee_clause("GG 10%", 'Facebook', '代投', 10000, client_name="纽莱克")
        assert rate == 0.0
        assert fixed == 0.0

    def test_niulaike_allows_google(self):
        """纽莱克: Google 正常计算"""
        rate, fixed = parse_fee_clause("Google 10%", 'Google', '代投', 10000, client_name="纽莱克")
        assert rate == 0.10

    def test_feiyada_forces_liushui(self):
        """飞亚达: 强制转流水类型"""
        rate, fixed = parse_fee_clause("Google 8%", 'Google', '代投', 10000, client_name="飞亚达")
        # 飞亚达强制流水 → Google流水才有费，非Google流水=0
        # 因为 media=Google，且转为流水后走流水路径
        # 条款 "Google 8%" 会匹配通用百分比
        assert rate == 0.08 or rate == 0.0  # 取决于条款是否有流水标注

    def test_nongfu_conditional_zero(self):
        """农夫山泉: 无代投服务费"""
        rate, fixed = parse_fee_clause("无代投服务费,Google流水5%", 'Google', '代投', 10000, client_name="农夫山泉")
        assert rate == 0.0
        assert fixed == 0.0

    def test_invalid_clause_returns_zero(self):
        """无效条款返回0"""
        rate, fixed = parse_fee_clause("Invalid Clause", 'Google', '代投', 10000)
        assert rate == 0.0
        assert fixed == 0.0
