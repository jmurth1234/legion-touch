#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Build the two big lists of the keyboard from lists that others maintain. The same versions always give the same files.

words.txt has each word, how common it is, and whether it may be suggested:
0 never, 1 always, 2 if swear words are not blocked, 3 if slurs are not blocked either.
The words come from the SCOWL dictionaries for hunspell and from wordfreq, which counts books, subtitles, news and web
pages. No dictionary has words such as "unmute", so the words that people use count too, if they do not look like typos.

misspellings.txt has the known misspellings from codespell that are not words, and what they should be.

The other lists here are written by hand. They only have what these sources lack or get wrong:

    pacman -S hunspell hunspell-en_gb hunspell-en_us    # 2026.02.25
    pip install wordfreq==3.1.1 codespell==2.4.3
    ./make-words.py
"""
from pathlib import Path
import re
from string import ascii_lowercase
import subprocess
import tempfile

DICTIONARIES = Path("/usr/share/hunspell")
SCALE = 4_000_000  # uses in this many words of text
COMMON = 2         # a suggestion must be at least this common, or typos turn into words that few people know
IN_USE = 0.1       # words outside the dictionaries that are at least this common are taken as correct,
LIKE_A_TYPO = 100  # unless one letter makes them a word that is this many times as common, or codespell has them
NEVER, SWEARING, SLUR = 0, 2, 3  # whether a word may be suggested; the others are True or False
SLANG_COUNT = 60   # slang counts as at least this common
WORD = re.compile(r"[A-Za-z]+(?:'[a-z]+)?")

# Words with 's that are not possessives
CONTRACTIONS = set("""he's here's how's it's let's she's that's there's what's when's where's who's why's""".split())

# The dictionaries only have these with a capital, but people mostly type them in lower case, with another meaning
NOT_NAMES = set("nan nans eco rom roms geez indy dem del les que sur mon una emp uzi snr afro mani".split())

# Known, so that they are not corrected, and suggested only if the dictionary has them too and does not say otherwise
SLANG = """lol lmao lmfao rofl omg omfg wtf wth tbh idk idc idgaf rn imo imho btw brb afk irl fyi tldr nvm smh ngl
    ikr iirc afaik ffs jfc bbl gtg ofc obvs prolly tho thru cuz cos coz bc gonna wanna gotta kinda sorta dunno
    lemme gimme innit yeah yep yup nah nope ok okay hmm mhm umm uhh ugh meh aww haha hahaha hehe heh wow woah
    yay oops ooh aah welp bruh bro sis fam vibe vibes sus cringe meme memes emoji gif gifs app apps wifi pls plz thx
    ty np yw ily ur gf bf etc vs online offline mins secs hrs hz fps bluetooth usb hdmi gpu cpu ssd config
    discord steam youtube reddit github linux ubuntu arch plasma kde gnome kwin wayland proton steamos cachyos
    fuck fucks fucked fucker fuckers fucking shit shits shitty shite bullshit bollocks wanker wankers twat twats
    arse arsehole arseholes cunt cunts bastard bastards piss pissed bitch bitches damn crap bloody
    trans enby nonbinary queer tory tories labour bbc brexit covid xmas aint ahh ohh hmmm
    spotify whatsapp snapchat instagram tiktok netflix linkedin tumblr pinterest gmail uber airbnb ebay paypal
    xbox playstation nintendo minecraft fortnite twitch roblox photoshop firefox vpn dlc rpg gta mmo tesco asda""".split()

# Between American and British spelling. A result that is not a word does no harm.
SPELLINGS = [(re.compile(american), british) for american, british in (
    ("or", "our"), ("er(?=(s|ed|ing)?$)", "re"), ("fiber", "fibre"), ("center", "centre"), ("center(?=ed|ing)", "centr"),
    ("e", "ae"), ("e", "oe"), ("l(?=(ed|ings?|[eo]rs?|ists?|ous|en|ery|ry)$)", "ll"), ("ll(?=(ments?|ful|fully|s)?$)", "l"),
    ("yz", "ys"), ("ense", "ence"), ("sulf", "sulph"), ("og(?=s?$)", "ogue"), ("skept", "scept"), ("mold", "mould"),
    ("plow", "plough"), ("maneuver", "manoeuvre"),
)]
# These are other words than "arbour" and so on
NOT_AMERICAN = set("arbor colorectal tele sher deva glebe borg dora pandora seta penne plage forme".split())

def forms(name, keep=lambda line: True):
    """Every form of the words in a dictionary, from the entries that `keep` accepts."""
    lines = (DICTIONARIES / f"{name}.dic").read_text().splitlines()[1:]
    with tempfile.NamedTemporaryFile("w", suffix=".dic") as part:
        kept = [line for line in lines if keep(line)]
        part.write("\n".join([str(len(kept)), *kept, ""]))
        part.flush()
        out = subprocess.run(["unmunch", part.name, DICTIONARIES / f"{name}.aff"],
                             capture_output=True, text=True, check=True).stdout
    return {form for form in map(str.strip, out.split("\n")) if WORD.fullmatch(form) and form != "i"}


def taboo(line):
    """Whether the dictionary itself says not to suggest this entry."""
    return "!" in line.partition("/")[2]


def listed(name):
    """The words in one of the hand-written lists."""
    lines = Path(__file__).with_name(name).read_text().splitlines()
    return {word for line in lines if not line.startswith("#") for word in line.split()}


def mistakes():
    """The words that the keyboard always corrects to another one."""
    lines = (line.split("\t") for line in Path(__file__).with_name("fixes.txt").read_text().splitlines())
    return {mistake for mistake, fixed in lines if mistake != fixed.lower()}


def misspellings():
    """The misspellings that codespell knows, with what each one can mean."""
    from codespell_lib import __file__ as package
    lines = Path(package).with_name("data").joinpath("dictionary.txt").read_text().splitlines()
    pairs = (line.split("->") for line in lines)
    return {typo: [fix.strip() for fix in fixes.split(",") if fix.strip()] for typo, fixes in pairs}


def one_letter_away(word):
    """Everything that a missed, added, wrong or swapped letter can make of a word."""
    for start, end in ((word[:i], word[i:]) for i in range(len(word) + 1)):
        yield start + end[1:]
        yield start + end[1:2] + end[:1] + end[2:]
        for letter in ascii_lowercase:
            yield start + letter + end
            yield start + letter + end[1:]


def used_elsewhere(words, frequencies, misspelt):
    """Names and terms that people use and the dictionaries lack, without the usual typos."""
    corrected = mistakes() | misspelt.keys()

    def is_typo(word, n):
        return word in corrected or any(words.get(other, ("", 0))[1] >= LIKE_A_TYPO * n for other in one_letter_away(word))

    found = {word: n * SCALE for word, n in frequencies.items() if n * SCALE >= IN_USE and re.fullmatch("[a-z]{3,}", word)}
    return {word for word, n in found.items() if word not in words and not is_typo(word, n)}


def with_s(words, word):
    """The other British spelling of a word such as "realize", or None if there is no choice."""
    other = re.sub(r"(?<=[a-z]{2})iz(?=(e|es|ed|ing|ers?|able|ations?|ational)$)", "is", word)
    # "seize" and "sizes" are not spelled with an s: "seise" and "sises" are other, rare words
    return other if other != word and other in words and not re.match("(pr|se|out|re)iz", word) else None


def prefer_s(words):
    """Offer "realise" before "realize": most people in Britain write that, and both are correct.

    For the few words where they are not, such as "surprise", fixes.txt has the other one."""
    for word in list(words):
        if other := with_s(words, word):
            low, high = sorted((words[word][1], words[other][1]))
            suggest = may_suggest(word, high)
            words[word], words[other] = (word, low, suggest), (other, high, suggest)


def british_forms(word):
    """What an American spelling can be in British, if it is a word at all."""
    for american, british in SPELLINGS:
        for match in re.finditer(american, word):
            yield word[:match.start()] + british + word[match.end():]


def credit_british(words, british, american):
    """People write of "fiberglass" far more than of "fibreglass", as most of them are American. That does not make it rare."""
    for word in (word for word in american - british - NOT_AMERICAN if len(word) > 3):
        for other in british & set(british_forms(word)):
            if words[other][0] != other:
                continue  # a name, such as "Caesar"
            n = max(words[word][1], words[other][1])
            words[other] = (other, n, may_suggest(other, n))


def may_suggest(form, count):
    if form in ("a", "I"):
        return True
    if len(form) == 1 or (form.endswith("'s") and form.lower() not in CONTRACTIONS):
        return False
    if form.startswith("I'"):  # neither lower case nor a title to Python
        return True
    # Codes such as HDMI, and words that few people have heard of, only count as spelled right
    return (form.islower() or form.istitle()) and (count >= COMMON or "'" in form)


def shown(form, count, names):
    """Names keep their capital, unless they are rare, or are more often something else in lower case.

    Of two letters, only a few are names: the others are symbols and codes, such as "Mb", "Eu" and "Ps".
    """
    stem = form.partition("'")[0]
    is_name = stem in names or stem in ("I", "Mr") or (stem.istitle() and len(stem) != 2 and stem.lower() not in NOT_NAMES)
    return form if is_name and (count >= COMMON or stem == "I") else form.lower()


def mark_kinds(words, slurs, swearing):
    """Tell apart the words that are offensive, or are really a mistake."""
    kinds = dict.fromkeys(swearing, SWEARING) | dict.fromkeys(slurs, SLUR) | dict.fromkeys(mistakes(), NEVER)
    for word in kinds.keys() & words.keys():
        n = words[word][1]
        words[word] = (word, n, kinds[word] if may_suggest(word, n) else NEVER)


def sure_fixes(words, misspelt):
    """The misspellings with only one meaning, if the keyboard may suggest that."""
    def offered(word):
        return words.get(word.lower(), ("", 0, False))[2] == 1

    done = mistakes()
    return {typo: fixes[0] for typo, fixes in misspelt.items()
            if len(fixes) == 1 and WORD.fullmatch(typo) and typo not in words and typo not in done and all(map(offered, fixes[0].split()))}


def build(frequencies, misspelt):
    def count(word):
        return round(frequencies.get(word, 0) * SCALE)

    result = {}
    names = listed("names.txt")
    slurs = listed("slurs.txt")
    swearing = {form.lower() for form in forms("en_GB", taboo)} | listed("swear-words.txt")

    def order(form):
        """Lower case first, so that "will" does not turn into "Will". Only a few names come before that."""
        return form.partition("'")[0] not in names, not form.islower(), not form.istitle(), form

    british = forms("en_GB")
    for form in sorted(british, key=order):
        n = count(form.lower())
        result.setdefault(form.lower(), (shown(form, n, names), n, may_suggest(form, n)))
    for form in sorted(forms("en_US")):  # not a mistake, but not British either, unless it is a name such as "Romania"
        word = form.lower()
        only_a_name = form == word not in british and word in result and result[word][0].partition("'")[0] not in names  # as "Honor"
        if word not in result or only_a_name:
            n = count(word)
            is_name = form.partition("'")[0].istitle()
            result[word] = (shown(form, n, names), n, may_suggest(form, n)) if is_name else (word, n, False)
    credit_british(result, *({form for form in forms(language) if form.islower()} for language in ("en_GB", "en_US")))
    prefer_s(result)
    for word in SLANG:
        form, n, suggest = result.get(word, (word, 0, False))
        result[word] = (word, max(n, SLANG_COUNT), suggest)
    found = used_elsewhere(result, frequencies, misspelt)
    known = listed("known-words.txt")
    if needless := sorted(known & (result.keys() | found)):
        print("known-words.txt does not need:", *needless)
    for word in found | known | swearing | slurs:
        result.setdefault(word, (word, count(word), False))
    mark_kinds(result, slurs, swearing)
    return [result[word] for word in sorted(result)]


def main():
    from wordfreq import get_frequency_dict
    here = Path(__file__).parent
    misspelt = misspellings()
    words = build(get_frequency_dict("en", wordlist="large"), misspelt)
    fixes = sure_fixes({form.lower(): (form, n, suggest) for form, n, suggest in words}, misspelt)
    (here / "words.txt").write_text("".join(f"{form}\t{n}\t{int(suggest)}\n" for form, n, suggest in words))
    (here / "misspellings.txt").write_text("".join(f"{typo}\t{fix}\n" for typo, fix in sorted(fixes.items())))
    print(len(words), "words,", sum(suggest == 1 for _, _, suggest in words), "may be suggested,", len(fixes), "misspellings")


if __name__ == "__main__":
    main()
