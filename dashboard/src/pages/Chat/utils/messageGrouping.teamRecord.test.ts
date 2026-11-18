import { describe, expect, it } from "vitest";

import { groupConsecutiveAssistantMessages, groupMemberRecords } from "./messageGrouping";
import type { ChatMessage } from "../hooks/useChat";

const HOST = "AGT_HOST";

function msg(id: string, speaker: string | undefined, text = "x"): ChatMessage {
  return {
    id,
    role: "assistant",
    content: text,
    speakerAgentId: speaker,
    timestamp: 1,
    status: "done",
  } as ChatMessage;
}

describe("groupMemberRecords", () => {
  it("folds consecutive member answers into one record", () => {
    const messages = [
      msg("h1", HOST, "分派中"),
      msg("m1", "AGT_A", "安全：先补校验"),
      msg("m2", "AGT_B", "前端：先补 loading"),
      msg("v1", HOST, "结论：先补校验"),
    ];
    const groups = groupMemberRecords(
      groupConsecutiveAssistantMessages(messages, HOST),
      HOST,
    );
    expect(groups).toHaveLength(3);
    expect(groups[1].memberRecord?.map((group) => group.messages[0].id)).toEqual([
      "m1",
      "m2",
    ]);
    expect(groups[1].messages.map((item) => item.id)).toEqual(["m1", "m2"]);
    // The host's own bubbles stay in the main flow.
    expect(groups[0].memberRecord).toBeUndefined();
    expect(groups[2].memberRecord).toBeUndefined();
  });

  it("does not fold across a host bubble", () => {
    const messages = [
      msg("m1", "AGT_A"),
      msg("h1", HOST, "收到"),
      msg("m2", "AGT_B"),
    ];
    const groups = groupMemberRecords(
      groupConsecutiveAssistantMessages(messages, HOST),
      HOST,
    );
    expect(groups.map((group) => group.memberRecord?.length ?? 0)).toEqual([0, 0, 0]);
  });

  it("leaves a lone member answer alone", () => {
    const messages = [msg("h1", HOST), msg("m1", "AGT_A")];
    const groups = groupMemberRecords(
      groupConsecutiveAssistantMessages(messages, HOST),
      HOST,
    );
    expect(groups).toHaveLength(2);
    expect(groups[1].memberRecord).toBeUndefined();
  });

  it("changes nothing without a host id", () => {
    const messages = [msg("m1", "AGT_A"), msg("m2", "AGT_B")];
    const plain = groupConsecutiveAssistantMessages(messages, undefined);
    expect(groupMemberRecords(plain, undefined)).toBe(plain);
  });

  it("keeps user messages out of the record", () => {
    const user = {
      id: "u1",
      role: "user",
      content: "问题",
      timestamp: 1,
      status: "done",
    } as ChatMessage;
    const messages = [user, msg("m1", "AGT_A"), msg("m2", "AGT_B")];
    const groups = groupMemberRecords(
      groupConsecutiveAssistantMessages(messages, HOST),
      HOST,
    );
    expect(groups[0].messages[0].id).toBe("u1");
    expect(groups[1].memberRecord).toHaveLength(2);
  });
});
