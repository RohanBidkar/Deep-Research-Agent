from __future__ import annotations

import json
import os
import re
from typing import Any, Callable
from urllib.parse import urlparse

from deepagents import create_deep_agent
from langchain_core.messages import AIMessage
from langchain_core.tools import tool
from langchain_groq import ChatGroq
from tavily import TavilyClient

ProgressCallback = Callable[[dict[str, Any]], None]
MAX_QUERY_CHARS = 140


class DeepResearchService:
    def __init__(self, groq_api_key: str, model_name: str, max_tokens: int) -> None:
        self._llm = ChatGroq(
            groq_api_key=groq_api_key,
            model=model_name,
            temperature=0,
            max_tokens=max_tokens,
        )

    def _build_tools(
        self,
        *,
        progress_callback: ProgressCallback | None = None,
        max_results: int,
        max_snippet_chars: int,
    ) -> list[Any]:
        tavily_key = os.getenv("TAVILY_API_KEY", "").strip()
        if not tavily_key:
            raise RuntimeError("TAVILY_API_KEY is missing. Web search is required for deep research.")

        client = TavilyClient(api_key=tavily_key)
        search_calls = 0

        def tavily_search(query: str) -> str:
            nonlocal search_calls
            search_calls += 1
            normalized_query = " ".join(query.split())[:MAX_QUERY_CHARS]
            progress_value = min(78, 12 + search_calls * 14)
            if progress_callback is not None:
                progress_callback(
                    {
                        "percent": progress_value,
                        "message": f"Running search #{search_calls}: {normalized_query}",
                    }
                )

            raw = client.search(
                query=normalized_query,
                max_results=max_results,
                include_answer=False,
                include_raw_content=False,
            )
            results = raw.get("results", [])

            if progress_callback is not None:
                for item in results[:3]:
                    url = item.get("url")
                    if url:
                        progress_callback(
                            {
                                "percent": min(84, progress_value + 6),
                                "message": f"Checking source: {url}",
                            }
                        )

            simplified = [
                {
                    "title": item.get("title"),
                    "url": item.get("url"),
                    "content": (item.get("content") or "")[:max_snippet_chars],
                }
                for item in results
            ]
            return json.dumps(
                {
                    "query": normalized_query,
                    "results": simplified,
                }
            )

        @tool("tavily_search")
        def tavily_search_tool(query: str) -> str:
            """Search the web and return trusted sources with summaries."""
            return tavily_search(query)

        return [tavily_search_tool]

    def run(
        self,
        *,
        topic: str,
        objectives: str,
        progress_callback: ProgressCallback | None = None,
    ) -> dict[str, Any]:
        if progress_callback is not None:
            progress_callback({"percent": 5, "message": "Planning research strategy..."})

        research_plan = self._generate_research_plan(topic=topic, objectives=objectives, compact=False)
        if progress_callback is not None:
            for idx, query in enumerate(research_plan, start=1):
                progress_callback(
                    {
                        "percent": min(10 + idx * 2, 18),
                        "message": f"Planned query #{idx}: {query}",
                    }
                )

        try:
            result = self._invoke_agent(
                topic=topic,
                objectives=objectives,
                research_plan=research_plan,
                progress_callback=progress_callback,
                compact=False,
            )
        except Exception as exc:
            error_message = str(exc).lower()
            if self._is_tool_failure(error_message):
                if progress_callback is not None:
                    progress_callback(
                        {
                            "percent": 22,
                            "message": "Model tool call failed. Switching to resilient fallback mode...",
                        }
                    )
                result = self._invoke_without_tools(
                    topic=topic,
                    objectives=objectives,
                    research_plan=research_plan,
                    progress_callback=progress_callback,
                    compact=True,
                )
            elif "request too large" in error_message or "rate_limit_exceeded" in error_message:
                if progress_callback is not None:
                    progress_callback(
                        {
                            "percent": 22,
                            "message": "Token limit reached. Retrying in ultra-compact mode...",
                        }
                    )
                research_plan = self._generate_research_plan(topic=topic, objectives=objectives, compact=True)
                try:
                    result = self._invoke_agent(
                        topic=topic,
                        objectives=objectives,
                        research_plan=research_plan,
                        progress_callback=progress_callback,
                        compact=True,
                    )
                except Exception as compact_exc:
                    compact_error = str(compact_exc).lower()
                    if self._is_tool_failure(compact_error):
                        if progress_callback is not None:
                            progress_callback(
                                {
                                    "percent": 24,
                                    "message": "Compact tool call failed. Using resilient fallback mode...",
                                }
                            )
                        result = self._invoke_without_tools(
                            topic=topic,
                            objectives=objectives,
                            research_plan=research_plan,
                            progress_callback=progress_callback,
                            compact=True,
                        )
                    else:
                        raise
            else:
                raise

        final_text = ""
        messages = result.get("messages", [])
        for message in reversed(messages):
            if isinstance(message, AIMessage):
                final_text = str(message.content)
                break
            content = getattr(message, "content", None)
            if content:
                final_text = str(content)
                break

        if not final_text:
            raise RuntimeError("Research agent did not return a report.")

        if progress_callback is not None:
            progress_callback({"percent": 90, "message": "Cross-checking claims and synthesizing report..."})

        sources = self._extract_sources(final_text)
        evidence_matrix = self._extract_evidence_matrix(final_text)
        source_assessments = self._assess_sources(sources)
        quality_checks = self._build_quality_checks(final_text, sources, evidence_matrix)

        return {
            "report_markdown": final_text,
            "sources": sources,
            "research_plan": research_plan,
            "source_assessments": source_assessments,
            "evidence_matrix": evidence_matrix,
            "quality_checks": quality_checks,
        }

    def _invoke_agent(
        self,
        *,
        topic: str,
        objectives: str,
        research_plan: list[str],
        progress_callback: ProgressCallback | None,
        compact: bool,
    ) -> dict[str, Any]:
        prompt = self._build_prompt(
            topic=topic,
            objectives=objectives,
            research_plan=research_plan,
            compact=compact,
        )
        tools = self._build_tools(
            progress_callback=progress_callback,
            max_results=2 if compact else 3,
            max_snippet_chars=140 if compact else 220,
        )
        agent = create_deep_agent(model=self._llm, tools=tools, system_prompt=prompt)
        return agent.invoke(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": f"Research this topic and return only final markdown report: {topic}",
                    }
                ]
            }
        )

    def _invoke_without_tools(
        self,
        *,
        topic: str,
        objectives: str,
        research_plan: list[str],
        progress_callback: ProgressCallback | None,
        compact: bool,
    ) -> dict[str, Any]:
        tavily_key = os.getenv("TAVILY_API_KEY", "").strip()
        if not tavily_key:
            raise RuntimeError("TAVILY_API_KEY is missing. Web search is required for deep research.")
        client = TavilyClient(api_key=tavily_key)

        notes: list[str] = []
        max_results = 2 if compact else 3
        snippet_chars = 120 if compact else 180

        for index, query in enumerate(research_plan, start=1):
            if progress_callback is not None:
                progress_callback(
                    {
                        "percent": min(30 + index * 12, 78),
                        "message": f"Fallback search #{index}: {query}",
                    }
                )

            raw = client.search(
                query=query[:MAX_QUERY_CHARS],
                max_results=max_results,
                include_answer=False,
                include_raw_content=False,
            )
            for item in raw.get("results", [])[:max_results]:
                title = (item.get("title") or "Untitled").strip()
                url = (item.get("url") or "").strip()
                content = (item.get("content") or "").strip()[:snippet_chars]
                if url:
                    notes.append(f"- {title} | {url} | {content}")
            if len(notes) >= 8:
                break

        notes_block = "\n".join(notes[:8])
        objective_line = objectives.strip() or "No extra objectives were provided."
        fallback_prompt = (
            "Write a deep research markdown report from these web notes.\n"
            "Use sections: Executive Summary, Key Findings, Detailed Analysis, Evidence Matrix, Risks and Limitations, Recommendations, Sources.\n"
            "Include an evidence table with columns Claim | Evidence | Source.\n"
            "Be concise and factual.\n"
            f"Topic: {topic}\n"
            f"Objectives: {objective_line}\n\n"
            f"Web notes:\n{notes_block}"
        )
        response = self._llm.invoke(fallback_prompt)
        content = getattr(response, "content", "")
        if not content:
            raise RuntimeError("Fallback synthesis failed to produce report content.")

        return {"messages": [AIMessage(content=str(content))]}

    @staticmethod
    def _is_tool_failure(error_message: str) -> bool:
        return (
            "tool_use_failed" in error_message
            or "failed to call a function" in error_message
            or "failed_generation" in error_message
        )

    @staticmethod
    def _build_prompt(*, topic: str, objectives: str, research_plan: list[str], compact: bool) -> str:
        objective_line = objectives.strip() or "No extra objectives were provided."
        plan_lines = "\n".join(f"- {query}" for query in research_plan)
        search_rule = "- Run exactly 2 tavily_search calls.\n" if compact else "- Run 3 tavily_search calls.\n"
        word_rule = "- Keep report <= 420 words.\n" if compact else "- Keep report <= 560 words.\n"
        return (
            "You are a deep research agent. You must use tavily_search for deep web research.\n"
            "Rules:\n"
            f"{search_rule}"
            "- Cross-check key claims across multiple sources.\n"
            "- Prefer primary or high-credibility sources.\n"
            "- Include links for key claims.\n"
            f"{word_rule}"
            "- Avoid generic statements. Every section must contain concrete facts, metrics, dates, or named examples.\n"
            f"Topic: {topic}\n"
            f"Objectives: {objective_line}\n\n"
            "Planned search angles:\n"
            f"{plan_lines}\n\n"
            "Required output format (Markdown):\n"
            "# Executive Summary\n"
            "# Key Findings\n"
            "# Detailed Analysis\n"
            "# Evidence Matrix\n"
            "# Risks and Limitations\n"
            "# Recommendations\n"
            "# Sources\n"
            "In Evidence Matrix, use a markdown table with columns: Claim | Evidence | Source.\n"
            "In Sources, include clickable markdown links for every citation."
        )

    @staticmethod
    def _generate_research_plan(*, topic: str, objectives: str, compact: bool) -> list[str]:
        objective_line = objectives.strip()
        base_queries = [
            f"{topic} latest developments 2025 2026",
            f"{topic} measurable impact statistics case study",
            f"{topic} risks limitations security legal concerns",
        ]
        if objective_line:
            base_queries[1] = f"{topic} {objective_line[:90]} data evidence"
        if compact:
            return base_queries[:2]
        return base_queries

    @staticmethod
    def _extract_sources(report_markdown: str) -> list[str]:
        urls = re.findall(r"https?://[^\s)\]]+", report_markdown)
        deduped: list[str] = []
        seen: set[str] = set()

        for url in urls:
            clean_url = url.rstrip(".,;")
            if clean_url in seen:
                continue
            seen.add(clean_url)
            deduped.append(clean_url)

        return deduped

    @staticmethod
    def _extract_evidence_matrix(report_markdown: str) -> list[dict[str, str]]:
        rows: list[dict[str, str]] = []
        lines = report_markdown.splitlines()

        for line in lines:
            if "|" not in line:
                continue
            normalized = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if len(normalized) < 3:
                continue
            if normalized[0].lower() == "claim":
                continue
            if set("".join(normalized)) <= {"-", ":", " "}:
                continue
            rows.append(
                {
                    "claim": normalized[0],
                    "evidence": normalized[1],
                    "source": normalized[2],
                }
            )
        return rows

    @staticmethod
    def _assess_sources(sources: list[str]) -> list[dict[str, Any]]:
        high_trust_domains = {
            "nature.com",
            "science.org",
            "nih.gov",
            "nasa.gov",
            "who.int",
            "wikipedia.org",
            "arxiv.org",
            "reuters.com",
            "bloomberg.com",
        }
        results: list[dict[str, Any]] = []
        for url in sources:
            domain = (urlparse(url).netloc or "").lower().replace("www.", "")
            score = 45
            reason = "General web source."
            if domain.endswith(".gov") or domain.endswith(".edu"):
                score = 86
                reason = "Institutional domain (.gov/.edu)."
            elif domain in high_trust_domains:
                score = 78
                reason = "Known high-credibility publisher."
            elif any(domain.endswith(suffix) for suffix in [".org", ".int"]):
                score = 64
                reason = "Non-commercial domain."
            elif any(domain.endswith(suffix) for suffix in [".com", ".io", ".ai"]):
                score = 52
                reason = "Commercial domain; verify claims carefully."

            label = "High" if score >= 75 else "Medium" if score >= 55 else "Low"
            results.append(
                {
                    "url": url,
                    "domain": domain or "unknown",
                    "score": score,
                    "label": label,
                    "reason": reason,
                }
            )
        return results

    @staticmethod
    def _build_quality_checks(
        report_markdown: str, sources: list[str], evidence_matrix: list[dict[str, str]]
    ) -> dict[str, Any]:
        word_count = len(report_markdown.split())
        flags: list[str] = []

        if len(sources) < 4:
            flags.append("Low citation count: fewer than 4 sources.")
        if not evidence_matrix:
            flags.append("Evidence matrix table missing or unparsable.")
        if word_count < 260:
            flags.append("Report may be too short for deep research.")

        return {
            "word_count": word_count,
            "source_count": len(sources),
            "has_evidence_matrix": len(evidence_matrix) > 0,
            "flags": flags,
        }
