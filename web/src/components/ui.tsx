import * as RadixSelect from '@radix-ui/react-select'
import { Check, ChevronDown } from 'lucide-react'

export const btn = {
  primary:
    'inline-flex h-8 items-center justify-center rounded-md bg-accent px-3 text-[13px] font-medium text-white hover:bg-accent-deep disabled:opacity-40 disabled:hover:bg-accent',
  quiet:
    'inline-flex h-8 items-center justify-center gap-1.5 rounded-md border border-rule bg-surface px-3 text-[13px] hover:border-muted disabled:opacity-40',
}

type Option = { value: string; label: string; hint?: string }

export function Select({ value, onChange, options, label }: { value: string; onChange: (v: string) => void; options: Option[]; label: string }) {
  return (
    <RadixSelect.Root value={value} onValueChange={onChange}>
      <RadixSelect.Trigger
        aria-label={label}
        className="inline-flex h-8 items-center gap-1.5 rounded-md border border-rule bg-surface px-2.5 text-[13px] hover:border-muted"
      >
        <RadixSelect.Value />
        <RadixSelect.Icon>
          <ChevronDown size={14} className="text-muted" />
        </RadixSelect.Icon>
      </RadixSelect.Trigger>
      <RadixSelect.Portal>
        <RadixSelect.Content
          position="popper"
          align="end"
          sideOffset={4}
          className="z-50 min-w-[var(--radix-select-trigger-width)] rounded-md border border-rule bg-surface p-1"
        >
          <RadixSelect.Viewport>
            {options.map((o) => (
              <RadixSelect.Item
                key={o.value}
                value={o.value}
                className="relative flex cursor-pointer select-none flex-col rounded px-2.5 py-1.5 pr-8 text-[13px] outline-none data-[highlighted]:bg-accent-soft"
              >
                <RadixSelect.ItemText>{o.label}</RadixSelect.ItemText>
                {o.hint && <span className="text-xs text-muted">{o.hint}</span>}
                <RadixSelect.ItemIndicator className="absolute right-2 top-2">
                  <Check size={14} />
                </RadixSelect.ItemIndicator>
              </RadixSelect.Item>
            ))}
          </RadixSelect.Viewport>
        </RadixSelect.Content>
      </RadixSelect.Portal>
    </RadixSelect.Root>
  )
}
