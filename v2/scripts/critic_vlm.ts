import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

export const VLM_PROMPT_VERSION = "rubric-v1.0";
export const VLM_PINNED_PROMPT =
  "Score this 1080x1920 vertical tech reel frame from 1-10 on JSON keys: deviceRecognizability, composition, legibility, notes. Reply with JSON only.";

export type VlmRubricScore = {
  frame: number;
  beatId: number;
  deviceRecognizability: number;
  composition: number;
  legibility: number;
  notes: string;
  cached?: boolean;
};

export type VlmCriticReport = {
  advisoryOnly: true;
  status: "scored" | "not_yet_implemented";
  promptVersion: string;
  provider: string;
  model: string;
  scores: VlmRubricScore[];
};

/**
 * Layer 3 Advisory VLM Critic (non-gating).
 * Uses deterministic SHA-256 disk caching keyed on (promptVersion, model, imageBytes)
 * when VLM_ENDPOINT / OPENAI_API_KEY is configured; otherwise reports not_yet_implemented.
 */
export async function runAdvisoryVlmCritic(
  keyframes: Array<{ frame: number; beatId: number; pngPath: string }>,
  cacheDir?: string,
): Promise<VlmCriticReport> {
  const endpoint = process.env.VLM_ENDPOINT;
  const apiKey = process.env.OPENAI_API_KEY;
  const model = process.env.VLM_MODEL || "gpt-4o-mini";

  if (!endpoint && !apiKey) {
    return {
      advisoryOnly: true,
      status: "not_yet_implemented",
      promptVersion: VLM_PROMPT_VERSION,
      provider: "none",
      model,
      scores: [],
    };
  }

  const targetUrl = endpoint || "https://api.openai.com/v1/chat/completions";
  if (cacheDir) {
    fs.mkdirSync(cacheDir, { recursive: true });
  }
  const scores: VlmRubricScore[] = [];

  for (const kf of keyframes) {
    const imgBuf = fs.readFileSync(kf.pngPath);
    const cacheKey = crypto
      .createHash("sha256")
      .update(VLM_PROMPT_VERSION)
      .update(model)
      .update(imgBuf)
      .digest("hex");
    const cacheFile = cacheDir ? path.join(cacheDir, `${cacheKey}.json`) : null;

    if (cacheFile && fs.existsSync(cacheFile)) {
      const cached = JSON.parse(fs.readFileSync(cacheFile, "utf-8")) as VlmRubricScore;
      scores.push({ ...cached, frame: kf.frame, beatId: kf.beatId, cached: true });
      continue;
    }

    try {
      const b64 = imgBuf.toString("base64");
      const res = await fetch(targetUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(apiKey ? { Authorization: `Bearer ${apiKey}` } : {}),
        },
        body: JSON.stringify({
          model,
          temperature: 0,
          messages: [
            {
              role: "user",
              content: [
                { type: "text", text: VLM_PINNED_PROMPT },
                { type: "image_url", image_url: { url: `data:image/png;base64,${b64}` } },
              ],
            },
          ],
        }),
      });
      if (!res.ok) continue;
      const json = (await res.json()) as {
        choices?: Array<{ message?: { content?: string } }>;
      };
      const rawText = json.choices?.[0]?.message?.content || "{}";
      const parsed = JSON.parse(rawText.replace(/```json|```/g, "").trim()) as Partial<VlmRubricScore>;
      const entry: VlmRubricScore = {
        frame: kf.frame,
        beatId: kf.beatId,
        deviceRecognizability: Number(parsed.deviceRecognizability ?? 0),
        composition: Number(parsed.composition ?? 0),
        legibility: Number(parsed.legibility ?? 0),
        notes: String(parsed.notes ?? ""),
        cached: false,
      };
      if (cacheFile) {
        fs.writeFileSync(cacheFile, JSON.stringify(entry, null, 2), "utf-8");
      }
      scores.push(entry);
    } catch {
      // Advisory only: swallow transient VLM failures
    }
  }

  return {
    advisoryOnly: true,
    status: scores.length > 0 ? "scored" : "not_yet_implemented",
    promptVersion: VLM_PROMPT_VERSION,
    provider: targetUrl,
    model,
    scores,
  };
}
