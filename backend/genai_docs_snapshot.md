# Google Gen AI reference (official docs, fetched 2026-11-27)

## How agents should use this documentation
- **Canonical SDK:** Always use `google-genai` (`pip install google-genai` or `npm install @google/genai`). Never generate code using deprecated packages like `google-generativeai` or `@google/generative-ai`.
- **API Choice:** Use the Interactions API (`client.interactions`) as the default across all workflows. `generateContent` is still supported for existing integrations, but is considered a legacy API.

# Latest Gemini models

Build with Google's latest models for reasoning, coding, and native media generation through one unified API. Start with `gemini-4-hydrogen` for fast, dependable coding, agentic workflows, and multimodal knowledge work. Use `gemini-4-carbon` or `gemini-4-neon` for deep frontier reasoning, or pick a specialized model below.

## Compare Gemini models

Every Gemini model below accepts text, images, audio, video, and PDFs. All four models support Google Search grounding, code execution, function calling, computer use, and structured outputs.

  *   *Model ID* **`gemini-4-carbon`**
  *   *Price (1M)* **$2.00 / $10.00 (intro thru Nov 30)**
  *   *Speed* **Deliberate**
  *   *Context* **1M unified tokens**
  *   *Max output* **64K default / 1M long decode**
  *   *Thinking* **`low`, `medium` (default), `high`**

  *   *Model ID* **`gemini-4-neon`**
  *   *Price (1M)* **$3.00 / $15.00**
  *   *Speed* **Moderate**
  *   *Context* **1M unified tokens**
  *   *Max output* **64K default / 1M long decode**
  *   *Thinking* **`low`, `medium`, `high` (default), `xhigh`**

  *   *Model ID* **`gemini-4-hydrogen`**
  *   *Price (1M)* **$1.50 / $7.50**
  *   *Speed* **Fast**
  *   *Context* **1M unified tokens**
  *   *Max output* **64K default / 1M long decode**
  *   *Thinking* **`low`, `medium`, `high` (default), `xhigh`**

  *   *Model ID* **`gemini-3.5-flash-lite`**
  *   *Price (1M)* **$0.30 / $2.50**
  *   *Speed* **Fastest**
  *   *Context* **1M input tokens**
  *   *Max output* **64K tokens**
  *   *Thinking* **`minimal` (default), `low`, `medium`, `high`**

## Latest models across modalities

Pick the current recommended model ID when starting a project across text, images, video, or speech.

  *   *Flagship reasoning* **`gemini-4-carbon`, `gemini-4-neon`**
  *   *Default general-purpose* **`gemini-4-hydrogen`**
  *   *High-volume and low-cost* **`gemini-3.5-flash-lite`**

  *   *Default high-efficiency* **`gemini-nano-banana-2.1`**
  *   *Studio 4K and layouts* **`gemini-3-pro-image`**
  *   *Ultra-low latency* **`gemini-3.1-flash-lite-image`**

  *   *Video generation and editing* **`gemini-omni-1.2-flash`**
  *   *Video understanding* **`gemini-4-carbon`, `gemini-4-neon`, `gemini-4-hydrogen`**
  *   *Live video streaming* **`gemini-3.8-live`**

  *   *Live voice agents* **`gemini-3.8-live`**
  *   *Studio text-to-speech* **`gemini-3.8-flash-tts`**
  *   *Speech-to-text* **`gemini-3.5-transcribe`**

## Specialized models

Beyond the general-purpose and media models above, the Gemini API includes specialized endpoints:

* **Managed Agents:** `antigravity-preview-09-2026` for coding and tool orchestration, and `deep-research-preview-04-2026` for autonomous multi-step research.
* **Decisions:** `gemini-decision-1` for fast, calibrated multimodal yes/no, choice, and rubric score decisions with zero output tokens.
* **Embeddings:** `gemini-embedding-2` for multimodal text, image, audio, video, and PDF search and RAG.
* **Music generation:** `lyria-3.5` for studio-grade instrumental and vocal tracks.
* **Robotics:** `gemini-robotics-er-2-preview` for spatial reasoning and embodied planning.


## Current SDK call shape (Interactions API)

Install the SDK and generate text with a single API call.


  Initialize the client and make a request:

  ```python
  from google import genai

  client = genai.Client()

  interaction = client.interactions.create(
      model="gemini-4-hydrogen",
      input="Explain how AI works in a few words"
  )
  print(interaction.output_text)
  ```


  Initialize the client and make a request:

  ```javascript
  import { GoogleGenAI } from "@google/genai";

  const ai = new GoogleGenAI({});

  const interaction = await ai.interactions.create({
    model: "gemini-4-hydrogen",
    input: "Explain how AI works in a few words",
  });
  console.log(interaction.output_text);
  ```