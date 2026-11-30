export function EmptyState({ image, title, children }: { image: string; title: string; children?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-md border-2 bg-card p-8 text-center brutal-shadow">
      <img src={image} alt="" className="h-24 w-36 object-contain" />
      <p className="font-mono text-base font-bold">{title}</p>
      {children && <p className="text-[13px] text-muted-foreground">{children}</p>}
    </div>
  );
}
