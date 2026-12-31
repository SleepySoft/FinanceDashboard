---
date: 2026-10-30
tags: [AI工程, Agent, Prompt工程, 学习资源, 大厂资料]
summary: Agent编排+Prompt优化的canonical学习清单（用户要求：只要大厂或有头有脸的，不要自媒体）：Anthropic/OpenAI/Google/Microsoft官方+DSPy/TextGrad+课程。
source: 对话回溯
---

# Agent 编排与 Prompt 优化学习资源（大厂 canonical 清单）

用户要求：AI 大厂或有头有脸的人的资源，不要自媒体；YouTube 可以。

## Agent 编排（批次1已确认现行有效）

- **Anthropic**《Building Effective Agents》（2024-12，canonical 起点）+ docs 教程/workflow patterns +《Writing effective tools for LLM agents》（2025-09，5条原则：消费者文档视角/最小信息/可组合/正面描述/给错误出路）
- **OpenAI**《A Practical Guide to Building Agents》PDF（cookbook 区：设计模式/工具/护栏）+ Agents SDK（evals 内置）
- **Google**《Agents》whitepaper（Kaggle）+ ADK multi-agent（GitHub google/adk-docs）
- **Microsoft**《AI Agents for Beginners》（GitHub，21课+视频）
- Anthropic multi-agent research system 博客（orchestrator-worker+并行研究阶段+共享上下文）

## Prompt 优化（待搜批次）

- Anthropic prompt engineering docs/tutorials、OpenAI cookbook PE guide
- **DSPy**（Stanford Omar Khattab，程序化 prompt 优化事实标准）、Humanloop PE guide、TextGrad
- Google PE whitepaper

## 课程/YouTube

- DeepLearning.AI short courses（LangGraph Multi-Agent / crewAI 等，免费）
- Berkeley CS194/294 LLM Agents 课（YouTube）
- LangChain Academy（Harrison Chase）、Anthropic/Claude Academy
- Latent Space podcast、AI Engineer Summit talks
- Karpathy Software 3.0、YC AI Startup School、Jim Fan（NVIDIA Voyager）
- **Chip Huyen《AI Engineering》**（O'Reilly 2025，agents 章节）
