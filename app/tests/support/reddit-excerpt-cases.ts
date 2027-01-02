// Synthetic cases from the approved design 7b8bff2; no real review text.
const longSample = "**Nose:** ripe orchard fruit and fresh oak. **Palate:** honey, toasted cereal and a soft thread of smoke. **Finish:** warming spice, cocoa, dry wood and a lingering sweetness."
export const excerptCases = {
  labels: "**Nose:** pear &amp; oak. **Palate:** gentle spice. **Finish:** soft smoke.",
  mixed: "# A sample dram\n- *Soft fruit* and _oak_.\n2. **Very rounded**, with toast.\nFinish: cocoa.",
  links: "**Nose:** [pear and oak](https://notes.example.test/sample). https://archive.example.test/sample",
  javascript: "**Palate:** [sweet oak](javascript:alert('sample')) and gentle spice.",
  html: '<b>Nose:</b> pear &amp; oak. <script>alert("sample")</script>',
  cutBold: "Nose: peat and lemon. **The palate opens with soft oak and warm honey",
  cutWord: Array.from(longSample).slice(0, 160).join(""),
  whitespace: " \n\t ",
  oneLiner: "A little pear, soft smoke and a dry finish.",
} as const
