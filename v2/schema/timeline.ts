import Ajv2020 from "ajv/dist/2020";
import timelineJsonSchema from "./timeline.schema.json";
import type {
  Beat,
  MicroCue,
  SafeZone,
  Screen,
  ScreenLine,
  SfxEvent,
  VideoTimelineV2,
  WordTiming,
} from "../src/types/timeline";

export type Timeline = VideoTimelineV2;
export type {
  Beat,
  MicroCue,
  SafeZone,
  Screen,
  ScreenLine,
  SfxEvent,
  VideoTimelineV2,
  WordTiming,
};

const ajv = new Ajv2020({ allErrors: true, strict: false });
const validateTimeline = ajv.compile<VideoTimelineV2>(timelineJsonSchema);

/**
 * Runtime validator backed directly by the Pydantic-generated timeline.schema.json
 * (Single Source of Truth: v2/schema/timeline_model.py).
 */
export const TimelineSchema = {
  parse(data: unknown): Timeline {
    if (!validateTimeline(data)) {
      const details = ajv.errorsText(validateTimeline.errors, { separator: "; " });
      throw new Error(`TimelineSchema validation failed: ${details}`);
    }
    return data;
  },
};
