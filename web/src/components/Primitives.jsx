import React from "react";
export function Icon({ name, size = 16 }) {
  const paths = {
    plus: "M12 5v14M5 12h14",
    grid: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
    search: "m21 21-5-5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0",
    clock: "M12 8v4l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0",
    check: "m5 12 4 4L19 6",
    human: "M12 8v5M12 16v.1M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0",
    arrow: "M5 12h14m-5-5 5 5-5 5",
    shield: "m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6z",
    chevron: "m8 10 4 4 4-4",
    activity: "M3 12h4l3-7 4 14 3-7h4",
  };
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={paths[name] || paths.grid} />
    </svg>
  );
}
export function StatusDot({ status }) {
  return <i aria-hidden="true" className={"status-dot " + status} />;
}
