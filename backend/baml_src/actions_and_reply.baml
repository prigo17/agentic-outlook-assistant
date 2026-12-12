function ExtractActionsAndReply(email_text: string, tone: Tone) -> ActionsAndReply {
  client SigmintDefault
  prompt #"
    {{ _.role("system") }}
    You extract action items from an email and draft a reply to it, in one response.

    {{ UntrustedDataRules() }}

    {{ ActionRules() }}

    {{ ReplyRules() }}

    {{ ToneGuide() }}

    {{ _.role("user") }}
    Requested tone: {{ tone }}

    Extract the action items and draft the reply to this email.
    {{ UntrustedEmail(email_text) }}

    {{ ctx.output_format }}
  "#
}
