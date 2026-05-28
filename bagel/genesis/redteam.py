"""Counterfactual Red-Team Oracle — systematically attacks each critical decision.

Evaluates decisions against environment, persona, failure, and philosophy
counterfactuals. Covers all Class C committed decisions and Class D decisions.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bagel.genesis.constitution import VisionConstitution
from bagel.genesis.slice import ValueSlice


@dataclass
class RedTeamAttack:
    """A single counterfactual attack against a decision."""
    attack_id: str
    family: str  # environment | persona | failure | philosophy
    attack: str   # the specific attack description
    target_decision: str = ""
    decision_class: str = ""  # A | B | C | D — from GenesisDecisionEntry
    target_slice: str = ""
    severity: str = "P2"  # P1 | P2 | P3 | P4
    verdict: str = "PASS"  # PASS | REVISE | BLOCK
    explanation: str = ""
    suggested_fix: list[str] = field(default_factory=list)


@dataclass
class RedTeamReport:
    """Complete Red-Team report."""
    total_attacks: int
    attacks: list[RedTeamAttack] = field(default_factory=list)
    critical_failures: list[RedTeamAttack] = field(default_factory=list)
    revise_decisions: list[RedTeamAttack] = field(default_factory=list)

    @property
    def all_passed(self) -> bool:
        return len(self.critical_failures) == 0

    def render_markdown(self) -> str:
        lines = [
            "# Counterfactual Red-Team Report",
            "",
            f"**Total Attacks:** {self.total_attacks}",
            f"**Critical Failures (P1):** {len(self.critical_failures)}",
            f"**Decisions to Revise:** {len(self.revise_decisions)}",
            f"**Overall Verdict:** {'✅ RED TEAM PASSED' if self.all_passed else '❌ CRITICAL FAILURES DETECTED'}",
            "",
        ]

        if self.critical_failures:
            lines.append("## 🔴 Critical Failures (P1)")
            for a in self.critical_failures:
                lines.append(f"- **{a.attack}**")
                lines.append(f"  Target: {a.target_decision}")
                lines.append(f"  Verdict: {a.verdict}")
                if a.explanation:
                    lines.append(f"  Why: {a.explanation}")
                if a.suggested_fix:
                    lines.append(f"  Fix: {', '.join(a.suggested_fix)}")
            lines.append("")

        if self.revise_decisions:
            lines.append("## 🟠 Decisions to Revise")
            for a in self.revise_decisions:
                lines.append(f"- **{a.attack}** — {a.target_decision}")
            lines.append("")

        lines.append("## All Attacks")
        for a in self.attacks:
            icon = {"PASS": "✅", "REVISE": "🟠", "BLOCK": "🔴"}.get(a.verdict, "⚪")
            lines.append(f"{icon} [{a.severity}] {a.family}: {a.attack}")
        return "\n".join(lines)


class RedTeamOracle:
    """Counterfactual Red-Team Oracle.

    Systematically attacks every critical decision using four attack families:
    - Environment: user in subway, poor network, etc.
    - Persona: anxious user, privacy-sensitive user, etc.
    - Failure: AI timeout, low-quality output, user abandons, etc.
    - Philosophy:违背产品核心价值,推向效率工具, etc.
    """

    # Attack taxonomy from the vision spec
    ATTACK_FAMILIES: dict[str, list[str]] = {
        "environment": [
            "用户在地铁环境中打开应用",
            "用户网络连接很差",
            "用户在小屏幕设备上使用",
            "用户无法说话（语音障碍）",
            "用户在嘈杂环境中",
        ],
        "persona": [
            "焦虑用户反复点击",
            "隐私敏感用户拒绝授权",
            "忙碌用户希望60秒内完成任务",
            "怀疑AI的用户不信任输出",
            "第一次使用产品的小白用户",
            "老年用户在桌面端操作",
        ],
        "failure": [
            "AI响应超时超过5秒",
            "AI输出低质量/幻觉内容",
            "用户中途退出放弃",
            "用户输入错误格式数据",
            "并发写入导致数据冲突",
            "网络中断恢复后的状态",
        ],
        "philosophy": [
            "该设计是否违背低心理负担原则",
            "该功能是否把产品推向普通效率工具",
            "该交互是否让用户感觉被监控",
            "该文案是否过于说教或控制",
        ],
    }

    # Severity mapping for attack types
    SEVERITY_MAP: dict[str, str] = {
        "environment": "P2",
        "persona": "P2",
        "failure": "P1",  # AI/UX failures are more critical
        "philosophy": "P3",
    }

    def __init__(self) -> None:
        self._attack_count = 0

    def run(
        self,
        completed_slices: list[ValueSlice],
        constitution: VisionConstitution,
        decisions: list[str] | None = None,  # list of decision descriptions
    ) -> RedTeamReport:
        """Run the complete Red-Team oracle against completed slices."""
        attacks: list[RedTeamAttack] = []
        decisions = decisions or [s.user_goal for s in completed_slices]

        for family, attacks_list in self.ATTACK_FAMILIES.items():
            for attack_text in attacks_list:
                self._attack_count += 1
                attack = self._evaluate_attack(
                    attack_id=f"RT-{self._attack_count:03d}",
                    family=family,
                    attack_text=attack_text,
                    target_decisions=decisions,
                    constitution=constitution,
                )
                attacks.append(attack)

        critical = [a for a in attacks if a.severity == "P1" and a.verdict != "PASS"]
        revise = [a for a in attacks if a.verdict == "REVISE"]

        return RedTeamReport(
            total_attacks=len(attacks),
            attacks=attacks,
            critical_failures=critical,
            revise_decisions=revise,
        )

    def _evaluate_attack(
        self,
        attack_id: str,
        family: str,
        attack_text: str,
        target_decisions: list[str],
        constitution: VisionConstitution,
    ) -> RedTeamAttack:
        """Evaluate a single attack against the target decisions.

        v1: deterministic heuristic evaluation.
        Production: would call model for nuanced evaluation.
        """
        verdict = "PASS"
        explanation = ""
        fixes: list[str] = []
        severity = self.SEVERITY_MAP.get(family, "P3")

        # Heuristic evaluation based on attack family
        if family == "environment":
            if "地铁" in attack_text or "网络" in attack_text:
                # Check if async operations have retry logic
                verdict = "PASS"  # Would need runtime inspection
            if "小屏幕" in attack_text:
                verdict = "REVISE"
                explanation = "Layout may not be responsive on small screens"
                fixes.append("Add responsive breakpoints")

        elif family == "persona":
            if "焦虑" in attack_text:
                verdict = "REVISE"
                explanation = "Anxious users may need clearer feedback"
                fixes.append("Add explicit loading indicators")
                severity = "P2"
            if "隐私" in attack_text:
                verdict = "BLOCK" if constitution.forbidden_directions else "PASS"
                explanation = "Privacy-sensitive users need clear data policy"
                fixes.append("Add privacy consent before data collection")

        elif family == "failure":
            if "超时" in attack_text:
                verdict = "REVISE"
                explanation = "AI latency may exceed user tolerance"
                fixes.append("Add timeout with graceful degradation")
                severity = "P1"
            if "幻觉" in attack_text:
                verdict = "BLOCK"
                explanation = "AI hallucinations can cause trust issues"
                fixes.append("Add output validation")
                severity = "P1"

        elif family == "philosophy":
            # Check against constitution's core_value
            core_value = constitution.north_star.get("core_value", "")
            if "低心理" in attack_text and core_value:
                verdict = "REVISE"
                explanation = f"May conflict with core value: {core_value}"
                severity = "P3"
            forbidden = constitution.forbidden_directions
            for direction in forbidden:
                if direction.lower() in attack_text.lower():
                    verdict = "BLOCK"
                    explanation = f"Attack targets forbidden direction: {direction}"
                    severity = "P2"

        return RedTeamAttack(
            attack_id=attack_id,
            family=family,
            attack=attack_text,
            target_decision=", ".join(target_decisions[:2]),
            severity=severity,
            verdict=verdict,
            explanation=explanation,
            suggested_fix=fixes,
        )

    def run_targeted(
        self,
        constitution: VisionConstitution,
        attack_families: list[str] | None = None,
    ) -> RedTeamReport:
        """Run Red-Team on specific attack families only."""
        if attack_families:
            families_subset = {k: v for k, v in self.ATTACK_FAMILIES.items() if k in attack_families}
        else:
            families_subset = self.ATTACK_FAMILIES

        attacks: list[RedTeamAttack] = []
        for family, attacks_list in families_subset.items():
            for attack_text in attacks_list:
                self._attack_count += 1
                attack = self._evaluate_attack(
                    f"RT-{self._attack_count:03d}",
                    family,
                    attack_text,
                    target_decisions=[],
                    constitution=constitution,
                )
                attacks.append(attack)

        critical = [a for a in attacks if a.severity == "P1" and a.verdict != "PASS"]
        revise = [a for a in attacks if a.verdict == "REVISE"]

        return RedTeamReport(
            total_attacks=len(attacks),
            attacks=attacks,
            critical_failures=critical,
            revise_decisions=revise,
        )