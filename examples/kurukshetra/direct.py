import sys
from auteur.project import Project
p = Project(sys.argv[1])
f = p.film
f.update({
 "logline": "Day seventeen at Kurukshetra: amid nearly four million warriors, Karna and Arjuna finally meet, and a sinking chariot wheel decides the war.",
 "genre": "epic historical war", "target_minutes": 1,
 "style_lock": "Photoreal epic Indian historical war film, ancient Bharata, full-frame 16:9 image with no black bars or borders, warm low late-afternoon sun through thick ochre dust haze, bronze and saffron palette with deep blue shadows, film grain, no modern objects",
 "palette": "ochre dust, burnished gold, saffron, white horses, deep blue shadow",
 "budget_usd": 25.0, "subtitles": True,
 "audio": {"use_native_audio": True, "native_policy": "dialogue_only", "music": None, "ambience": None, "loudness_lufs": -14.0},
})
p.save_film(f)
C = [
 dict(id="char_arjuna", name="Arjuna", aliases=["Partha"], role="Pandava archer",
  description="Indian warrior prince, about 35, lean and powerful, wheat-brown skin, long black hair tied up under a tall golden crown, thin black mustache, no beard",
  stages=[dict(id="default", age="35", look="focused, fierce calm", wardrobe="gold breastplate over bare arms, gold armlets, white and gold dhoti, quiver on his back, huge dark-wood bow Gandiva with gold bands", marks="")],
  voice=dict(bible="male, mid-30s, clear firm baritone, measured, controlled")),
 dict(id="char_karna", name="Karna", aliases=["Radheya"], role="Kaurava commander",
  description="Indian warrior king, about 38, tall and broad, golden-bronze skin, long dark hair loose to the shoulders, short dark beard, a golden sun emblem on his chest plate",
  stages=[dict(id="default", age="38", look="proud, wounded dignity", wardrobe="dark bronze armour with a golden sun disc on the chest, red and gold dhoti, bronze arm guards, massive black bow Vijaya with silver inlay", marks="")],
  voice=dict(bible="male, late 30s, deep resonant bass, slow, proud, carrying")),
 dict(id="char_krishna", name="Krishna", aliases=["Keshava"], role="Arjuna's charioteer",
  description="Indian divine charioteer, ageless, dark blue-black skin, serene faint smile, long black hair under a gold crown with a single peacock feather",
  stages=[dict(id="default", age="ageless", look="calm, knowing", wardrobe="yellow silk garments, pearl and gold necklaces, holds the reins of four white horses", marks="")],
  voice=dict(bible="male, warm calm baritone, soft but absolute, unhurried")),
 dict(id="char_shalya", name="Shalya", role="Karna's charioteer",
  description="Indian old king, about 60, grey beard, silver crown, stern face",
  stages=[dict(id="default", age="60", look="reluctant", wardrobe="dark green and bronze armour, holds the reins of four black horses", marks="")],
  voice=dict(bible="male, 60s, gravelly")),
]
for c in C: p.put("character", c)
p.put("location", dict(id="loc_kurukshetra", name="Kurukshetra battlefield, day seventeen",
  description="A vast flat plain of trampled ochre earth to the horizon, with the battle raging everywhere: infantry clashing, "
              "war elephants, cavalry and hundreds of chariots locked in fighting in every direction; tall coloured banners; "
              "broken chariots and spent arrows on the ground; dust hanging in the air. Nobody stands watching.",
  lighting="low golden late-afternoon sun in the west, long shadows, thick dust haze", time_of_day="late afternoon"))
p.put("prop", dict(id="prop_arjuna_chariot", name="Arjuna's chariot",
  description="large ornate golden war chariot with two big spoked wheels, pulled by four WHITE horses, a tall saffron banner bearing the image of Hanuman the monkey god"))
p.put("prop", dict(id="prop_karna_chariot", name="Karna's chariot",
  description="heavy dark bronze war chariot with two big spoked wheels, pulled by four BLACK horses, a tall white banner bearing a coiled golden rope emblem"))

text = """EXT. KURUKSHETRA - DAY SEVENTEEN - LATE AFTERNOON
The battle rages across the whole plain. Arjuna's golden chariot (Krishna at the reins) and Karna's bronze chariot
(Shalya at the reins) cut through the fighting toward each other from opposite ends of the field.
At eighty metres they open fire. Arrows meet and shatter in the air between them.
Karna looses his serpent arrow at Arjuna's throat. Krishna presses the chariot down into the earth; the arrow takes
Arjuna's crown instead of his head.
Karna's left wheel sinks into the mud. He leaps down to free it.
KARNA: Arjuna, wait! Dharma forbids striking a man without his chariot.
KRISHNA: Where was dharma when Abhimanyu died alone? Now, Partha.
Arjuna looses the Anjalika arrow. It strikes Karna. He falls against the wheel as the sun sets behind Arjuna.
"""
A, K, KR, S = "char_arjuna", "char_karna", "char_krishna", "char_shalya"
AC, KC, L = "prop_arjuna_chariot", "prop_karna_chariot", "loc_kurukshetra"
beats = [
 dict(id="war", what="the whole plain is one huge battle"),
 dict(id="approach", what="the two chariots cut through the fighting toward each other", cause="war"),
 dict(id="duel", what="at eighty metres they shoot; arrows meet in the air", cause="approach"),
 dict(id="serpent", what="Karna's serpent arrow flies at Arjuna; Krishna presses the chariot down; it takes the crown",
      cause="duel", sets={"Arjuna's crown": "gone, his hair loose"}),
 dict(id="wheel", what="Karna's left wheel sinks; he jumps down and heaves at it", cause="serpent",
      sets={"Karna's chariot": "stuck, left wheel sunk in mud", "Karna": "on foot beside the wheel, bow on the ground"}),
 dict(id="plea", what="Karna asks Arjuna to wait", cause="wheel"),
 dict(id="reply", what="Krishna refuses and tells Arjuna to shoot", cause="plea"),
 dict(id="anjalika", what="Arjuna looses the Anjalika arrow; it flies and strikes Karna", cause="reply"),
 dict(id="fall", what="Karna falls against the wheel as the sun sets", cause="anjalika", sets={"Karna": "fallen, still"}),
]
def at(ax, kx, karna_on_foot=False):
    d = {AC: {"at": [ax, 0], "facing": KC}, KC: {"at": [kx, 0], "facing": AC},
         A: {"on": AC, "facing": K}, KR: {"on": AC, "facing": K}, S: {"on": KC, "facing": A}}
    d[K] = {"at": [kx - 1.5, -1.5], "facing": A} if karna_on_foot else {"on": KC, "facing": A}   # on foot: beside the sunken wheel
    return d
pos = {"war": at(-400, 400), "approach": at(-160, 160), "duel": at(-40, 40), "serpent": at(-40, 40)}
for b in ("wheel", "plea", "reply", "anjalika", "fall"):
    pos[b] = at(-40, 40, karna_on_foot=True)
staging = {"axis": [A, K], "side": "left", "sun": 270,
           "landmarks": {"the Pandava army fighting": [-600, 0], "the Kaurava army fighting": [600, 0],
                         "the setting sun": [-5000, 0]},
           "beats": pos}
p.put("scene", dict(id="scene_001", order=1, title="The last duel", location=L, time_of_day="late afternoon",
  characters=[A, K, KR, S], summary="Karna vs Arjuna, day 17", text=text, beats=beats, staging=staging))

WAR = "the battle rages in every direction behind them: soldiers fighting, elephants charging, chariots crossing; nobody watching"
shots = [
 # beat, name, duration, kind, chars, props, framing, angle, movement, action, sound, extras
 ("war", "plain", 3, "establishing", [], [], "extreme_wide", "high", "slow_push_in",
  "Aerial view: the whole plain is one huge battle to the horizon: dense infantry clashing, war elephants, cavalry, hundreds of chariots; dust rises; banners ripple",
  "the roar of battle, conch shells, war drums", {}),
 ("approach", "closing", 4, "action", [A, K, KR, S], [AC, KC], "extreme_wide", "high", "tracking",
  "High wide view: the two chariots race toward each other across the battlefield, the gap between them closing fast, fighting all around",
  "hooves, wind, distant battle", {"mode": "first_last"}),
 ("approach", "arjuna_cuts_through", 3, "action", [A, KR], [AC], "wide", "low", "tracking",
  "Arjuna's golden chariot with four white horses bursts through the fighting from frame left to frame right at full gallop, soldiers diving aside; Krishna drives, Arjuna stands with the great bow",
  "thundering hooves, wheels, clashing weapons", {"mode": "first_last"}),
 ("approach", "karna_cuts_through", 3, "action", [K, S], [KC], "wide", "low", "tracking",
  "Karna's bronze chariot with four black horses smashes through the fighting from frame right to frame left at full gallop; Shalya drives, Karna stands with the black bow",
  "thundering hooves, wheels, clashing weapons", {"mode": "first_last"}),
 ("duel", "two_shot", 3, "action", [A, K, KR, S], [AC, KC], "wide", "eye_level", "static",
  "Both chariots pull up eighty metres apart, side-on to us; Arjuna (frame left) and Karna (frame right) raise their bows at the same instant",
  "horses skidding, bows creaking", {}),
 ("duel", "arjuna_shoots", 2, "action", [A], [AC], "medium", "low", "static",
  "Arjuna draws to his ear and releases; the string snaps forward", "the twang of a great bow", {}),
 ("duel", "karna_shoots", 2, "action", [K], [KC], "medium", "low", "static",
  "Karna draws and releases in one motion; the string snaps forward", "the twang of a great bow", {}),
 ("duel", "arrows_meet", 3, "action", [A, K], [AC, KC], "wide", "eye_level", "static",
  "Two volleys of arrows streak across the frame from both sides and smash into each other in mid-air between the chariots, splinters bursting",
  "whistling arrows, cracking wood", {"link": {"type": "cause"}}),
 ("serpent", "karna_serpent", 3, "action", [K], [KC], "medium_close", "low", "static",
  "Karna nocks a black arrow shaped like a hooded serpent, its head glowing; he draws and releases toward frame left",
  "a hiss rising to a shriek", {}),
 ("serpent", "krishna_presses", 3, "action", [A, KR], [AC], "over_the_shoulder", "eye_level", "static",
  "Krishna stamps down and the golden chariot sinks knee-deep into the earth; at that instant a glowing serpent arrow flashes past and knocks the golden crown off Arjuna's head, his long hair spilling free",
  "a hiss, a metallic clang, earth groaning", {"camera": {"at": "behind:char_krishna"}, "link": {"type": "cause"}}),
 ("wheel", "wheel_sinks", 3, "action", [K, S], [KC], "medium", "low", "static",
  "The left wheel of Karna's bronze chariot plunges into wet mud and stops dead; the black horses rear; Karna leaps down",
  "sucking mud, horses screaming", {"from_beat": "serpent"}),
 ("wheel", "karna_heaves", 3, "action", [K], [KC], "medium_close", "eye_level", "handheld",
  "Karna, on foot, grips the sunken wheel with both hands and heaves, muscles straining, his bow lying in the mud",
  "mud, Karna's breath, distant battle", {}),
 ("plea", "karna_plea", 5, "dialogue", [K], [KC], "medium_close", "eye_level", "static",
  "Karna, beside his stuck wheel, looks up toward frame left and calls out",
  "wind", {"dialogue": [dict(speaker=K, line="Arjuna, wait! Dharma forbids striking a man without his chariot.", on_screen=True)]}),
 ("reply", "krishna_reply", 5, "dialogue", [KR, A], [AC], "medium", "eye_level", "static",
  "Krishna turns from the reins to Arjuna and speaks; Arjuna, crownless, listens with the bow in hand",
  "wind", {"dialogue": [dict(speaker=KR, line="Where was dharma when Abhimanyu died alone? Now, Partha.", on_screen=True)]}),
 ("anjalika", "arjuna_draws", 3, "action", [A], [AC], "medium_close", "low", "static",
  "Arjuna draws a crescent-headed arrow glowing gold to his ear and releases toward frame right",
  "a rising hum, then a thunderous release", {}),
 ("anjalika", "arrow_flies", 2, "action", [A, K], [AC, KC], "wide", "eye_level", "tracking",
  "The glowing crescent arrow streaks from frame left across the battlefield toward Karna at frame right",
  "a rising shriek", {"link": {"type": "cause"}}),
 ("anjalika", "impact", 2, "action", [K], [KC], "medium", "eye_level", "static",
  "The glowing arrow strikes Karna in the chest; he is thrown back against the sunken wheel",
  "a deep impact, then silence", {"link": {"type": "cause"}}),
 ("fall", "karna_falls", 4, "drama", [K], [KC], "wide", "low", "slow_push_in",
  "Karna slides down against the wheel into the mud and lies still; across the field, behind Arjuna's chariot, the red sun touches the horizon",
  "silence, then a single conch shell far away", {}),
 ("fall", "field", 4, "establishing", [A, K, KR, S], [AC, KC], "extreme_wide", "high", "pull_out",
  "High view pulling away: Karna lies by his stuck chariot, Arjuna's chariot stands eighty metres away, and around them the battle slowly stops as the sun sets",
  "wind, a single conch", {}),
]
for i, (beat, name, d, kind, chars, props, framing, angle, mv, action, sound, extra) in enumerate(shots, 1):
    sh = dict(id=f"shot_{i:02d}_{name}", scene="scene_001", order=i, duration=d, beat=beat, kind=kind,
              characters=chars, props=props, location=L, framing=framing, angle=angle, movement=mv,
              action=action, sound=sound, crowd=WAR, dialogue=extra.get("dialogue", []),
              mode=extra.get("mode", "first_frame"), camera=extra.get("camera", {}),
              from_beat=extra.get("from_beat"))
    if "link" in extra:
        sh["link"] = {**extra["link"], "to": f"shot_{i-1:02d}_{shots[i-2][1]}"}
    p.put("shot", sh)
print("ok", len(shots), sum(s[2] for s in shots), "s")
