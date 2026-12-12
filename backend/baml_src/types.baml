// Output and input types shared by every SigMint prompt.

enum Tone {
  PROFESSIONAL
  FRIENDLY
  CONCISE
  EMPATHETIC
}

class LabelScore {
  label string @description("One taxonomy label, copied exactly from the supplied taxonomy list.")
  score float @description("Confidence from 0.0 to 1.0 that the email matches this label.")
}

class ActionCandidate {
  actor string @description("Who must act: \"Me\" when the recipient is asked, \"Sender\" when the sender commits, or a named person.")
  action string @description("Short description of the action, in the email's own terms.")
  when_text string? @description("The time phrase copied exactly from the email (for example \"next Tuesday\"), or null when none is stated. Never convert it to a calendar date.")
  confidence float @description("Confidence from 0.0 to 1.0 that this is a real action item.")
}

class ReplyText {
  text string @description("The drafted reply body only, without subject line or signature block.")
}

class ActionsAndReply {
  actions ActionCandidate[] @description("Action items found in the email. Empty when there are none.")
  reply_text string @description("The drafted reply body only, without subject line or signature block.")
}
