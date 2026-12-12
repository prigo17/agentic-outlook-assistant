import type { Tone } from '../api/types';
import { TONE_OPTIONS } from '../domain/config';

interface ToneSelectProps {
  value: Tone;
  onChange: (tone: Tone) => void;
}

export function ToneSelect({ value, onChange }: ToneSelectProps) {
  return (
    <div className="field field-inline">
      <label htmlFor="tone-select">Tone</label>
      <select
        id="tone-select"
        value={value}
        onChange={(event) => {
          const next = TONE_OPTIONS.find((option) => option.value === event.target.value);
          if (next) onChange(next.value);
        }}
      >
        {TONE_OPTIONS.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </div>
  );
}
