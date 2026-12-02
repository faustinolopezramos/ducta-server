import "./Toggle.styles.css";

interface ToggleProps {
  label: string;
  value: boolean;
  onChange: (checked: boolean) => void;
}

export function Toggle({ label, value, onChange }: ToggleProps) {
  return (
    <label
      className="toggle__s2"
      >
      <span>{label}</span>
      <input
        type="checkbox"
        checked={value}
        onChange={(e) => onChange(e.target.checked)}
        className="toggle__s1"
      />
    </label>
  );
}
