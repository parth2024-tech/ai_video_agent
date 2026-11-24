import fs from "node:fs";

export type VlmRubricScore = {
  frame: number;
  beatId: number;
  deviceRecognizability: number;
  composition: number;
  legibility: number;
  notes: string;
};

export type VlmCriticReport = {
  advisoryOnly: true;
  status: "scored" | "skipped_no_vlm_endpoint";
  provider: string;
  scores: VlmRubricScore[];
};

/**
 * Layer 3 Advisory VLM Critic.
 * Evaluates keyframes against the visual quality rubric when an endpoint is configured,
 * and NEVER gates CI/build exit codes.
 */
export async function runAdvisoryVlmCritic(
  keyframes: Array<{ frame: number; beatId: number; pngPath: string }>,
): Promise<VlmCriticReport> {
  const endpoint = process.env.VLM_ENDPOINT;
  const apiKey = process.env.OPENAI_API_KEY;

  if (!endpoint && !apiKey) {
    return {
      advisoryOnly: true,
      status: "skipped_no_vlm_endpoint",
      provider: "none",
      scores: [],
    };
  }

  const targetUrl = endpoint || "https://api.openai.com/v1/chat/completions";
  const model = process.env.VLM_MODEL || "gpt-4o-mini";
  const scores: VlmRubricScore[] = [];

  for (const kf of keyframes) {
    try {
      const b64 = fs.readFileSync(kf.pngPath).toString("base64");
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
                {
                  type: "text",
                  text: "Score this 1080x1920 vertical tech reel frame from 1-10 on JSON keys: deviceRecognizability, composition, legibility, notes. Reply with JSON only.",
                },
                {
                  type: "image_url",
                  image_url: { url: `data:image/png;base64,${b64}` },
                },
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
      scores.push({
        frame: kf.frame,
        beatId: kf.beatId,
        deviceRecognizability: Number(parsed.deviceRecognizability ?? 0),
        composition: Number(parsed.composition ?? 0),
        legibility: Number(parsed.legibility ?? 0),
        notes: String(parsed.notes ?? ""),
      });
    } catch {
      // Advisory only: swallow transient VLM failures
    }
  }

  return {
    advisoryOnly: true,
    status: scores.length > 0 ? "scored" : "skipped_no_vlm_endpoint",
    provider: targetUrl,
    scores,
  };
}
