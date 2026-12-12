function ExtractActions(email_text: string) -> ActionCandidate[] {
  client SigmintDefault
  prompt #"
    {{ _.role("system") }}
    You extract action items from an email.

    {{ UntrustedDataRules() }}

    {{ ActionRules() }}

    Return an empty list when the email contains no action items.

    {{ _.role("user") }}
    Extract the action items from this email.
    {{ UntrustedEmail(email_text) }}

    {{ ctx.output_format }}
  "#
}
