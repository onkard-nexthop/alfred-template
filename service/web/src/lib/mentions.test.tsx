import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { peopleBySlackId, renderHtmlWithMentions } from "@/lib/mentions";

const PEOPLE = peopleBySlackId([
  { slack_id: "UDANALEEXX", name: "Dana Lee", slug: "dana-lee" },
  { slack_id: "USAMRIVERA", name: "Sam Rivera", slug: "sam-rivera" },
  { slack_id: "", name: "No Slack", slug: "no-slack" },
]);

function show(html: string) {
  return render(<MemoryRouter>{renderHtmlWithMentions(html, PEOPLE)}</MemoryRouter>).container;
}

describe("renderHtmlWithMentions", () => {
  it("links a known id to the People page with the name", () => {
    const c = show("<p>ping &lt;@UDANALEEXX&gt; now</p>");
    const a = c.querySelector("a");
    expect(a?.textContent).toBe("Dana Lee");
    expect(a?.getAttribute("href")).toBe("/people/dana-lee");
    expect(c.textContent).toBe("ping Dana Lee now");
  });

  it("keeps an unknown id as muted @id text", () => {
    const c = show("<p>&lt;@UNOBODYXYZ&gt;</p>");
    expect(c.querySelector("a")).toBeNull();
    const span = c.querySelector("span");
    expect(span?.textContent).toBe("@UNOBODYXYZ");
    expect(span?.className).toContain("text-muted-foreground");
  });

  it("handles the label form and several mentions in one line", () => {
    const c = show("<p>&lt;@UDANALEEXX|dana&gt; and &lt;@UNOBODYXYZ|bob&gt; and &lt;@UDANALEEXX&gt;</p>");
    expect(c.querySelectorAll("a")).toHaveLength(2);
    expect(c.textContent).toBe("Dana Lee and @UNOBODYXYZ and Dana Lee");
  });

  it("leaves text with no mention unchanged", () => {
    const c = show('<p>Plain <strong>text</strong> with <a href="https://x.test/a">a link</a></p>');
    expect(c.innerHTML).toBe('<p>Plain <strong>text</strong> with <a href="https://x.test/a">a link</a></p>');
  });

  it("shows the name without a nested link inside a link", () => {
    const c = show('<a href="https://x.test">see &lt;@UDANALEEXX&gt;</a>');
    expect(c.querySelectorAll("a")).toHaveLength(1);
    expect(c.textContent).toBe("see Dana Lee");
  });

  it("renders mentions in inline code and keeps code blocks literal", () => {
    const c = show("<p><code>&lt;@UDANALEEXX&gt;</code></p><pre><code>&lt;@UDANALEEXX&gt;</code></pre>");
    expect(c.querySelector("p code")?.textContent).toBe("Dana Lee");
    expect(c.querySelector("pre")?.textContent).toBe("<@UDANALEEXX>");
  });

  it("never injects HTML", () => {
    const c = show('<p>&lt;@UDANALEEXX|&lt;img src=x onerror=alert(1)&gt;&gt; <script>alert(1)</script><a href="javascript:alert(1)" onclick="x()">bad</a></p>');
    expect(c.querySelector("script")).toBeNull();
    expect(c.querySelector("img")).toBeNull();
    expect(c.querySelector("[onclick]")).toBeNull();
    expect(c.querySelector("a[href^='javascript']")).toBeNull();
  });

  it("collapses a bare mention in parentheses after the same name", () => {
    const c = show("<p>Ask Sam Rivera (&lt;@USAMRIVERA&gt;) today</p>");
    expect(c.textContent).toBe("Ask Sam Rivera today");
    expect(c.querySelectorAll("a")).toHaveLength(1);
  });

  it("collapses an inline-code mention in parentheses, case-insensitive, one or no space", () => {
    const c = show("<p>Sam Rivera (<code>&lt;@USAMRIVERA&gt;</code>) said</p><p>sam rivera<code>&lt;@USAMRIVERA&gt;</code></p>");
    expect(c.querySelector("p")?.textContent).toBe("Sam Rivera said");
    expect(c.querySelectorAll("p")[0].querySelectorAll("a")).toHaveLength(1);
    const c2 = show("<p>sam rivera(<code>&lt;@USAMRIVERA&gt;</code>) said</p>");
    expect(c2.textContent).toBe("Sam Rivera said");
  });

  it("does not collapse when a different name comes before the parentheses", () => {
    const c = show("<p>Dana Lee (<code>&lt;@USAMRIVERA&gt;</code>) said</p>");
    expect(c.textContent).toBe("Dana Lee (Sam Rivera) said");
  });

  it("does not collapse when the name matches but the id is unknown", () => {
    const c = show("<p>Sam Rivera (&lt;@UNOBODYXYZ&gt;) and Sam Rivera (<code>&lt;@UNOBODYXYZ&gt;</code>)</p>");
    expect(c.textContent).toBe("Sam Rivera (@UNOBODYXYZ) and Sam Rivera (@UNOBODYXYZ)");
  });

  it("collapses two people in one line", () => {
    const c = show("<p>Sam Rivera (<code>&lt;@USAMRIVERA&gt;</code>) and Dana Lee (&lt;@UDANALEEXX&gt;) met</p>");
    expect(c.textContent).toBe("Sam Rivera and Dana Lee met");
    expect(c.querySelectorAll("a")).toHaveLength(2);
  });
});

describe("sanitizer", () => {
  it("drops javascript:, data: and vbscript: hrefs", () => {
    const c = show('<a href="javascript:alert(1)">a</a><a href="data:text/html,x">b</a><a href="VBScript:x">c</a><a href=" java&#x0A;script:x">d</a>');
    expect(c.querySelectorAll("a[href]")).toHaveLength(0);
  });

  it("drops onclick, onerror and onmouseover handlers, and the style attribute", () => {
    const c = show('<p onclick="x()" style="color:red" onmouseover="x()">t</p><img src="/a.png" onerror="x()" style="x:y">');
    expect(c.querySelector("p")?.getAttributeNames()).toEqual([]);
    expect(c.querySelector("img")?.getAttributeNames()).toEqual(["src"]);
    expect(c.innerHTML).not.toMatch(/on\w+=|style=/i);
  });

  it("removes svg, style, iframe, script, object and embed with their content", () => {
    const c = show(
      "<p>keep</p><svg><text>svgtext</text><script>x</script></svg><style>b{}</style><iframe>iframetext</iframe>" +
        "<script>scripttext</script><object>objecttext</object><embed src='x'>",
    );
    expect(c.textContent).toBe("keep");
    for (const t of ["svg", "style", "iframe", "script", "object", "embed"]) expect(c.querySelector(t)).toBeNull();
  });

  it("shows the name with no nested link for inline code in a link", () => {
    const c = show('<a href="https://x.test/p"><code>&lt;@UDANALEEXX&gt;</code></a>');
    expect(c.querySelectorAll("a")).toHaveLength(1);
    expect(c.querySelector("a")?.textContent).toBe("Dana Lee");
  });

  it("keeps relative and https links", () => {
    const c = show('<a href="/tasks/x">r</a><a href="https://x.test/y">h</a>');
    expect(Array.from(c.querySelectorAll("a")).map((a) => a.getAttribute("href"))).toEqual(["/tasks/x", "https://x.test/y"]);
  });
});
