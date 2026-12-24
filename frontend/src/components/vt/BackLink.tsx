import { createLink } from "@tanstack/react-router";
import { Icon } from "./Icons";

/**
 * A link up one level. Its text is "← Findings", but the packaged fonts have no
 * "←", so a system font would draw it. That character, the first letter, gets no
 * size and the icon is shown in its place; the space after it is the gap.
 */
function BackAnchor({ children, ...props }: React.ComponentProps<"a">) {
  return (
    <a {...props} className="type-mono-sm inline-flex w-fit items-center rounded-sm text-muted-foreground hover:text-foreground hover:underline">
      <Icon name="arrowLeft" />
      <span className="block first-letter:text-[0px] first-letter:leading-[0]">← {children}</span>
    </a>
  );
}

export const BackLink = createLink(BackAnchor);
