# 🎨 BRANDING.md — ChirpSieve Brand Identity

This document outlines the visual identity, tone, and design system for **ChirpSieve**. This guide should be used by developers and designers when building the UI (especially during Phase 8: Streamlit UI Layer) to ensure a consistent, premium SaaS experience.

## 1. Brand Metaphor & Vibe
* **The Name:** Chirp (Twitter/Bird/Noise) + Sieve (Filtering/Extracting).
* **The Metaphor:** Filtering out the endless noise of social media to extract the "golden nuggets" (high-intent leads).
* **The Vibe:** Modern, precise, data-driven, and premium. It should feel like a high-end enterprise tool, not a cheap toy.

---

## 2. Color Palette
Since this is a data tool, a **Dark Mode** first approach works best. It reduces eye strain and makes colored badges pop.

### 🌌 Backgrounds (Dark Mode)
* **Main Background:** `#0B1120` (Deep Navy/Slate) — Gives a very premium, professional feel.
* **Card/Surface Background:** `#111827` (Dark Grayish Blue) — For tweet cards and sidebars.
* **Borders/Dividers:** `#1F2937` (Subtle Gray).

### 🎨 Accent Colors (The Brand)
* **Primary (The Sieve):** `#F59E0B` (Amber / Golden) — Represents the "golden leads" being filtered out.
* **Secondary (The Chirp):** `#0EA5E9` (Electric Cyan / Twitter Blue) — Represents the source of the data (X/Twitter).
* **Highlight/Hover:** `#10B981` (Emerald Green) — Used for "High Relevance" scores or success actions.

### 🚦 UI Status Colors
* **High Relevance (Score 70-100):** `#10B981` (Green)
* **Medium Relevance (Score 40-69):** `#F59E0B` (Amber/Yellow)
* **Low/Spam (Score <40):** `#EF4444` (Red)

---

## 3. Typography
Clean, modern, and highly legible fonts are essential for a data-heavy application.
* **Primary Font:** **Inter** or **Plus Jakarta Sans** (Sans-serif).
* **Monospace (for data/JSON/Code):** **JetBrains Mono** or **Fira Code**.
* **Hierarchy:**
  * **H1 / Logos:** Bold, tight letter spacing.
  * **Body Text:** Regular weight, high line-height (1.5) for readability.

---

## 4. Logo Concepts
If designing a logo, here are three metaphorical concepts:

1. **The Golden Mesh:** A minimalist geometric funnel or mesh (sieve) where blue dots (tweets) go in the top, and a single glowing golden dot (the lead) comes out the bottom.
2. **The Soundwave Filter:** A bird silhouette made of soundwaves that transition from chaotic/messy waves on the left to a single, clean, straight line on the right.
3. **The Target Bird:** The classic Twitter bird shape, but designed with precision crosshairs or radar rings around it in gold and cyan.

---

## 5. UI Elements & Styling (Streamlit Specs)
When building the Streamlit UI, use these CSS guidelines (to be implemented in `ui/styles.py`):

* **Corners (Border Radius):** Slightly rounded `8px` or `12px` (Modern SaaS look).
* **Shadows:** Soft, deep shadows for cards (e.g., `box-shadow: 0 4px 6px rgba(0,0,0,0.3)`).
* **Buttons:** 
  * *Primary action (Search):* Solid Cyan background with White text.
  * *Secondary action (Open on X):* Transparent with Cyan border and text (Outline).
* **Badges:** Pill-shaped `border-radius: 9999px` for relevance scores and AI notes.

---

## 6. Tone of Voice (AI Persona)
When the AI writes the `💡 AI Note` (reasoning) for a tweet, it should sound:
* **Objective:** "User is actively asking for..."
* **Analytical:** "High intent detected due to use of words like 'budget' and 'hire'."
* **Concise:** No fluff, no "I think", just direct analysis of the lead.
