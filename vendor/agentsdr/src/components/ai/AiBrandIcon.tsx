import { RiQwenAiFill } from "@remixicon/react";

export function AiBrandIcon({
  label,
  className = "size-8",
}: {
  identifier?: string;
  label: string;
  className?: string;
}) {
  return (
    <span
      title={label}
      aria-hidden="true"
      className={`inline-flex shrink-0 items-center justify-center rounded-lg bg-violet-50 text-[#615CED] ring-1 ring-inset ring-violet-100 dark:bg-violet-500/10 dark:ring-violet-500/20 ${className}`}
    >
      <RiQwenAiFill className="size-[62%]" />
    </span>
  );
}
