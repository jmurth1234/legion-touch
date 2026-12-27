#!/usr/bin/env python3
"""Build words.txt (word, count, may be suggested) for the keyboard.

Valid words come from the British hunspell dictionary; how common they are is estimated from
the English documentation installed on this computer plus a list of everyday words.
"""
import collections, concurrent.futures, glob, gzip, math, os, re, subprocess, sys

out = sys.argv[1]
D = "/usr/share/hunspell/en_GB"
word = re.compile(r"(?<![\w./@\\-])[A-Za-z][a-z]*(?:'[a-z]+)?(?![\w/@=(\\-])")

everyday = """the to i you and a it that of in is for on have be not this with but me so my just we are was
can do if at what or like they get your all know as one there about don't it's out up think i'm no when he go
time good would now how some see from good people want who more then really will them she well had make has
going here been too yeah that's right need why work back could did still because got should lol way say even
much need new by an any us our his her their him day love thing things today very over off only first please
thanks thank sorry maybe sure where down let something someone anyone nothing everything never always again also
than after before into other take come look feel mean thought said tell told give put use used keep last next
home night morning tomorrow yesterday week year years little big long old bad better best great nice fun
happy hard easy actually probably though through while same those these which were am does didn't doesn't can't
won't isn't wasn't aren't haven't hasn't wouldn't couldn't shouldn't i've i'll i'd you're you've you'll you'd
we're we've we'll they're they've he's she's there's what's let's who's hello hey okay stuff kind lot bit else
around another every most many few each both own being having doing making getting trying saying looking using
working talking typing playing watching reading writing eating sleeping start started stop stopped try tried
call called ask asked help find found play game games phone keyboard screen house money food water friend
friends family person man woman guy life world head hand part place point question problem idea reason name
word words message send sent read write wrote buy bought pay left end start wait stay live believe remember
understand guess hope wish hate care matter happen happened change open close turn show leave enough almost
already yet soon later early late once twice together away against between without since until ago under
myself yourself himself herself themselves two three four five six seven ten hundred half whole different
important real true wrong able weird funny stupid cool cute pretty quite literally basically definitely
exactly especially obviously honestly seriously anyway however instead rather whatever whenever whether
government country politics police school university job office car train bus road city town weather rain""".split()

def text(path):
    try:
        data = gzip.open(path).read() if path.endswith(".gz") else open(path, "rb").read()
        return data[:2_000_000].decode("utf-8", "ignore")
    except (OSError, EOFError):
        return ""

def count(paths):
    c = collections.Counter()
    for p in paths:
        t = re.sub(r"\\f.|\\-|<[^>]*>", lambda m: "-" if m[0] == "\\-" else "", text(p))
        lines = [l for l in t.splitlines() if not l.startswith((".", "'", "#"))]
        # Counting each file's words with a cap keeps repetitive manuals from dominating
        for w, n in collections.Counter(word.findall("\n".join(lines))).items():
            c[w] += min(n, 5)
    return c

if __name__ == "__main__":
    files = [p for s in "15678" for p in glob.glob(f"/usr/share/man/man{s}/*")]
    for base in ("/usr/share/help/C", "/usr/share/help/en_GB", "/usr/share/doc", "/usr/share/licenses"):
        for r, _, names in os.walk(base):
            files += [os.path.join(r, n) for n in names if n.endswith((".page", ".html", ".txt", ".md", ".docbook"))]
    files = files[:30000]
    counts = collections.Counter()
    with concurrent.futures.ProcessPoolExecutor(6) as pool:
        for c in pool.map(count, [files[i::48] for i in range(48)]):
            counts.update(c)
    lower = collections.Counter()
    for w, n in counts.items():
        lower[w.lower()] += n
    top = max(lower.values())
    for rank, w in enumerate(everyday):
        lower[w] += top / (1 + rank / 6)

    forms = subprocess.run(["unmunch", D + ".dic", D + ".aff"], capture_output=True, text=True).stdout.split("\n")
    forms = {f.strip() for f in forms if re.fullmatch(r"[A-Za-z]+(?:'[a-z]+)?", f.strip())}
    known = {f.lower() for f in forms}
    result = {}
    # Lower case first, so "will" is not turned into "Will"
    for f in sorted(forms, key=lambda f: (not f.islower(), not f.istitle(), f)):
        l = f.lower()
        if l in result:
            continue
        code = not (f.islower() or f.istitle())
        possessive = f.endswith("'s") and l not in everyday
        name = f.istitle()
        n = lower[l]
        # Obscure names and codes count as spelled right but are never put in your mouth
        suggest = not code and not possessive and (n >= 2 or not name) and len(f) > 1
        result[l] = (l if code or (name and n < 2) else f, n, int(suggest))
    for w in everyday:
        if w not in result:
            result[w] = (w, lower[w], 1)
    # Words the dictionary lacks but documents use a lot (linux, config, color)
    for w, n in lower.items():
        if w not in known and w not in result and n >= 25 and len(w) > 2:
            result[w] = (w, n, 0)
    slang = """lol lmao lmfao rofl omg omfg wtf wth tbh idk idc idgaf rn imo imho btw brb afk irl fyi tldr nvm smh ngl
        ikr iirc afaik ffs jfc bbl gtg ofc obvs prolly tho thru cuz cos coz bc gonna wanna gotta kinda sorta dunno
        lemme gimme innit yeah yep yup nah nope ok okay hmm mhm umm uhh ugh meh aww haha hahaha hehe heh wow woah
        yay oops ooh aah welp bruh bro sis fam vibe vibes sus cringe meme memes emoji gif gifs app apps wifi bluetooth
        online offline discord steam youtube reddit google linux ubuntu arch cachyos plasma kde gnome kwin wayland
        steamos proton legion keychron claude helium github config usb hdmi gpu cpu ssd fps hz mins secs hrs pls plz thx
        ty np yw ily ur gf bf etc vs fuck fucks fucked fucker fuckers fucking shit shits shitty shite bullshit bollocks
        wanker wankers twat twats arse arsehole arseholes cunt cunts bastard bastards piss pissed bitch bitches damn
        crap bloody trans enby nonbinary queer tory tories labour bbc eastenders""".split()
    for w in slang:
        l = w.lower()
        shown, n, s = result.get(l, (l, 0, 0))
        result[l] = (l, max(n, 60), s)
    with open(out, "w") as f:
        for shown, n, s in result.values():
            f.write(f"{shown}\t{n:.0f}\t{s}\n")
    print(len(files), "files,", len(result), "words,", sum(1 for r in result.values() if r[2]), "suggestable")
