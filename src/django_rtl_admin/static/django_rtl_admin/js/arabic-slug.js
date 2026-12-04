/* Live previews for ArabicSlugField. See slugs.py and romanize.py (simple scheme). */
(() => {
    "use strict";

    const arabic = /[\u0600-\u06ff\u0750-\u077f\u0870-\u08ff\ufb50-\ufdff\ufe70-\ufefc\u{10ec0}-\u{10eff}\u{1ee00}-\u{1eeff}]/u;
    const digits = "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹";
    const asciiDigits = (text) => text.replace(/[٠-٩۰-۹]/g, (ch) => digits.indexOf(ch) % 10);
    const stripEdges = (text) => text.replace(/^[-_]+|[-_]+$/g, "");

    function unicodeSlug(text) {
        return asciiDigits(text.normalize("NFKC"))
            .replace(/[\u061c\u0640\u064b-\u065f\u0670\u200e\u200f\u202a-\u202e\u2066-\u2069]/g, "")
            .replace(/[أإآٱ]/g, "ا").replace(/ؤ/g, "و").replace(/ئ/g, "ي")
            .toLowerCase().normalize("NFC").replace(/[^\p{L}\p{N}]+/gu, "-")
            .replace(/^-|-$/g, "");
    }

    // The simple romanizer retains written vowels and gemination. Capitalization
    // and medial apostrophes can be omitted: ASCII slugify discards them.
    const consonants = {
        ب: "b", ت: "t", ث: "th", ج: "j", ح: "h", خ: "kh", د: "d", ذ: "dh",
        ر: "r", ز: "z", س: "s", ش: "sh", ص: "s", ض: "d", ط: "t", ظ: "z",
        غ: "gh", ف: "f", ق: "q", ك: "k", ل: "l", م: "m", ن: "n", ه: "h",
        ڤ: "v", ڥ: "f",
    };
    const vowels = {"َ": "a", "ُ": "u", "ِ": "i"};
    const wawConsonantNext = new Set("اىيوة");
    const yehConsonantNext = new Set("اىوة");

    function redundantVowel(vowel, next, after, nextIsLast) {
        if (!next) return false;
        switch (vowel) {
            case "a": return "اآى".includes(next.ch) || (next.ch === "ة" && nextIsLast);
            case "u": return (next.ch === "ؤ" && nextIsLast) || (next.ch === "و" &&
                !next.doubled && !next.vowel && !wawConsonantNext.has(after?.ch));
            case "i": return (next.ch === "ئ" && nextIsLast) || (next.ch === "ي" &&
                !next.doubled && !next.vowel && !yehConsonantNext.has(after?.ch));
            default: return false;
        }
    }

    function simpleStem(letters) {
        let stem = "";
        for (const [i, {ch, doubled, vowel}] of letters.entries()) {
            const prev = letters[i - 1], next = letters[i + 1];
            const medial = prev && next;
            let mapped = consonants[ch] ?? ch;
            let trailing = vowel;
            const redundant = redundantVowel(vowel, next, letters[i + 2], i + 2 === letters.length);
            switch (ch) {
                case "ء":
                    mapped = "";
                    if (!medial) trailing = "";
                    break;
                case "أ": case "إ": case "ؤ": case "ئ":
                    if (!medial) {
                        mapped = {"أ": vowel || "a", "إ": "i", "ؤ": "u", "ئ": "i"}[ch];
                        trailing = "";
                    } else if (ch === "ؤ" && !vowel && !prev.vowel && !"اوي".includes(prev.ch)) {
                        mapped = "u";
                    } else if ((ch === "إ" || (ch === "ئ" && prev.vowel !== "i")) &&
                               !vowel && next.ch !== "ي") {
                        mapped = "i";
                    } else {
                        mapped = "";
                    }
                    break;
                case "ا": case "آ": case "ٱ": case "ى":
                    mapped = "a"; trailing = ""; break;
                case "ة":
                    mapped = next ? "t" : "a";
                    if (!next) trailing = "";
                    break;
                case "ع":
                    mapped = vowel && !doubled ? (redundant ? "" : vowel) : "a";
                    trailing = "";
                    break;
                case "و":
                    mapped = doubled || vowel || !prev || wawConsonantNext.has(next?.ch) ? "w" : "u";
                    break;
                case "ي":
                    mapped = doubled || vowel || !prev || yehConsonantNext.has(next?.ch) ? "y" : "i";
                    break;
            }
            stem += mapped;
            if (doubled && !(ch === "ل" && prev?.ch === "ل")) stem += mapped;
            if (!redundant) stem += trailing;
        }
        return stem;
    }

    function romanizeWord(run) {
        const letters = [];
        for (const ch of run) {
            const prev = letters[letters.length - 1];
            if (ch === "ّ") {
                if (prev) prev.doubled = true;
            } else if (vowels[ch]) {
                if (prev) prev.vowel = vowels[ch];
            } else if (!/[\u0640\u064b-\u065f\u0670]/.test(ch)) {
                letters.push({ch, doubled: false, vowel: ""});
            }
        }
        const base = letters.map((letter) => letter.ch).join("");
        if (/^[اٱ]لله$/.test(base)) return "allah";
        if (letters.length >= 4 && /^[اٱ]ل/.test(base)) {
            const first = letters[2];
            const sun = "تثدذرزسشصضطظلن".includes(first.ch);
            if (sun) first.doubled = false;
            return (sun ? "a" + consonants[first.ch] : "al") + "-" + simpleStem(letters.slice(2));
        }
        return simpleStem(letters);
    }

    function latinSlug(text) {
        const folded = text.replace(/[\ufb50-\ufdff\ufe70-\ufefc]+/g, (s) => s.normalize("NFKC"));
        const romanized = asciiDigits(folded.normalize("NFC"))
            .replace(/[\u0621-\u063a\u0640-\u065f\u0670\u0671\u06a4\u06a5]+/g, romanizeWord);
        // django.utils.text.slugify: ASCII encode (ignore), remove punctuation,
        // collapse Python whitespace/hyphen runs, preserve internal underscores.
        return stripEdges(romanized.normalize("NFKD").replace(/[^\x00-\x7f]/g, "")
            .toLowerCase().replace(/[^\w\-\x09-\x0d\x1c-\x20]/g, "")
            .replace(/[-\x09-\x0d\x1c-\x20]+/g, "-"));
    }

    function preview(text, mode, limit) {
        const slug = (mode === "latin" ? latinSlug(text) : unicodeSlug(text)) ||
            (arabic.test(text) ? "arabic" : "");
        const chars = Array.from(slug); // Python counts code points, not UTF-16 units.
        if (!limit || chars.length <= limit) return slug;
        const boundary = chars.lastIndexOf("-", limit);
        return chars.slice(0, boundary < 0 ? limit : boundary).join("").replace(/[-_]+$/, "");
    }

    // Both the stock admin and our legacy slug.js use this plugin for initial
    // and cloned rows. Only intercept marked targets, leaving their neighbors
    // (and the public URLify function) on the original implementation.
    const $ = window.django?.jQuery;
    const original = $?.fn.prepopulate;
    if (!original) return;
    $.fn.prepopulate = function(dependencies, maxLength, allowUnicode) {
        return this.each(function() {
            const field = $(this), mode = this.dataset.arabicSlugMode;
            if (mode !== "unicode" && mode !== "latin") {
                original.call(field, dependencies, maxLength, allowUnicode);
                return;
            }
            if (field.val() || this.disabled || this.dataset.rtlSlug === "off" || this.closest(".empty-form")) return;
            const sources = dependencies.map((selector) => $(selector));
            let edited = false;
            field.on("input change", () => { edited = true; });
            $(dependencies.join(",")).on("input keyup change focus", () => {
                if (!edited) field.val(preview(sources.map((s) => s.val() || "").join(" "), mode, maxLength));
            });
        });
    };
})();
