function ClassifyEmail(email_text: string, taxonomy: string[]) -> LabelScore[] {
  client SigmintDefault
  prompt #"
    {{ _.role("system") }}
    You classify an email against a fixed taxonomy of labels.

    {{ UntrustedDataRules() }}

    Return exactly one entry for every taxonomy label below, using each label
    exactly as written. Do not add labels that are not in the list. Each score
    is a number from 0.0 (no match) to 1.0 (clear match).

    Taxonomy:
    {% for label in taxonomy %}
    - {{ label }}
    {% endfor %}

    {{ _.role("user") }}
    Classify this email.
    {{ UntrustedEmail(email_text) }}

    {{ ctx.output_format }}
  "#
}
