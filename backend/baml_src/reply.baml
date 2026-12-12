function DraftReply(email_text: string, tone: Tone, hints: string[]) -> ReplyText {
  client SigmintDefault
  prompt #"
    {{ _.role("system") }}
    You draft a reply to an email.

    {{ UntrustedDataRules() }}

    {{ ReplyRules() }}

    {{ ToneGuide() }}

    {{ _.role("user") }}
    Requested tone: {{ tone }}
    {% if hints %}
    Points the user wants included (user-supplied, use only where they fit the email):
    {% for hint in hints %}
    - {{ hint }}
    {% endfor %}
    {% endif %}

    Draft the reply to this email.
    {{ UntrustedEmail(email_text) }}

    {{ ctx.output_format }}
  "#
}
