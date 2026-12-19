import sys
from auteur.project import Project
p = Project(sys.argv[1])
f = p.film
f.update({
 "logline": "Day seventeen at Kurukshetra: amid nearly four million warriors, Karna and Arjuna finally meet, and a sinking chariot wheel decides the war.",
 "genre": "epic historical war", "target_minutes": 1,
 "style_lock": "Photoreal epic Indian historical war film, ancient Bharata, widescreen cinematography, warm low late-afternoon sun through thick ochre dust haze, bronze and saffron palette with deep blue shadows, film grain, no modern objects",
 "palette": "ochre dust, burnished gold, saffron, white horses, deep blue shadow",
 "budget_usd": 25.0, "subtitles": True,
 "audio": {"use_native_audio": True, "music": None, "loudness_lufs": -14.0},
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
  description="A vast flat plain of trampled ochre earth to the horizon; ranks of war elephants, chariots, cavalry and infantry of two armies, millions strong, held back in a huge ring around an open clearing; tall coloured banners; broken chariots and spent arrows on the ground; dust hanging in the air",
  lighting="low golden late-afternoon sun from frame right, long shadows, thick dust haze", time_of_day="late afternoon"))
p.put("prop", dict(id="prop_arjuna_chariot", name="Arjuna's chariot",
  description="large ornate golden war chariot with two big spoked wheels, pulled by four white horses, a tall saffron banner bearing the image of Hanuman the monkey god"))
p.put("prop", dict(id="prop_karna_chariot", name="Karna's chariot",
  description="heavy dark bronze war chariot with two big spoked wheels, pulled by four black horses, a tall white banner bearing a coiled golden rope emblem"))
text = """EXT. KURUKSHETRA - DAY SEVENTEEN - LATE AFTERNOON
Two armies ring an open clearing. Thousands of conch shells sound.
Arjuna's golden chariot, Krishna at the reins, charges in. Karna's bronze chariot, Shalya at the reins, charges to meet it.
Arrows fill the sky. Karna's serpent arrow knocks the crown from Arjuna's head as Krishna presses the chariot into the earth.
Karna's wheel sinks into the mud. He leaps down to free it.
KARNA: Arjuna, wait! Dharma forbids striking a man without his chariot.
KRISHNA: Where was dharma when Abhimanyu died alone? Now, Partha.
Arjuna looses the Anjalika arrow. Karna falls against the wheel. His light rises into the setting sun.
"""
p.put("scene", dict(id="scene_001", order=1, title="The last duel", location="loc_kurukshetra",
  time_of_day="late afternoon", characters=["char_arjuna","char_karna","char_krishna","char_shalya"],
  summary="Karna vs Arjuna, day 17", text=text))
A, K, KR, S = "char_arjuna", "char_karna", "char_krishna", "char_shalya"
AC, KC, L = "prop_arjuna_chariot", "prop_karna_chariot", "loc_kurukshetra"
shots = [
 dict(d=8, chars=[], props=[], framing="extreme_wide", angle="high", movement="slow_push_in",
  action="Aerial view: two immense armies, millions of soldiers, war elephants and chariots in dense ranks to the horizon, form a giant ring around an empty clearing of ochre earth; dust rises; banners ripple",
  sound="thousands of conch shells and war drums across the plain"),
 dict(d=6, chars=[A, KR], props=[AC], framing="wide", angle="low", movement="dolly",
  action="Arjuna's golden chariot with four white horses charges from frame left toward frame right, Krishna holding the reins, Arjuna standing tall with the great bow; the Hanuman banner snaps in the wind",
  sound="thundering hooves, chariot wheels, wind on the banner"),
 dict(d=6, chars=[K, S], props=[KC], framing="wide", angle="low", movement="dolly",
  action="Karna's bronze chariot with four black horses charges from frame right toward frame left, Shalya at the reins, Karna standing with his black bow raised, the low sun blazing behind him",
  sound="hooves, iron-rimmed wheels, soldiers roaring"),
 dict(d=4, chars=[A], props=[], framing="medium_close", angle="eye_level", movement="slow_push_in",
  action="Arjuna draws the Gandiva bowstring back to his cheek, eyes locked toward frame right",
  sound="bowstring creaking, distant battle"),
 dict(d=4, chars=[K], props=[], framing="medium_close", angle="eye_level", movement="slow_push_in",
  action="Karna draws his black bow to full, the sun flaring behind his head, eyes locked toward frame left",
  sound="bowstring creaking, wind"),
 dict(d=8, chars=[A, K], props=[AC, KC], framing="extreme_wide", angle="high", movement="orbit",
  action="The two chariots circle each other in the clearing; dense volleys of arrows fly between them and collide mid-air in bursts of sparks",
  sound="whistling arrows, metal clashes, sparks"),
 dict(d=6, chars=[A, KR], props=[AC], framing="medium", angle="eye_level", movement="static",
  action="Krishna presses his foot down and the golden chariot sinks a hand's width into the earth as a glowing serpent-shaped arrow streaks in from frame right and knocks the golden crown from Arjuna's head",
  sound="hissing serpent arrow, a metallic clang"),
 dict(d=6, chars=[K], props=[KC], framing="wide", angle="low", movement="static",
  action="The left wheel of Karna's bronze chariot sinks deep into wet mud and stops; Karna leaps down and grips the wheel with both hands, straining to lift it",
  sound="sucking mud, horses neighing",
  dialogue=[dict(speaker=K, line="Arjuna, wait! Dharma forbids striking a man without his chariot.", on_screen=True)]),
 dict(d=6, chars=[KR, A], props=[AC], framing="medium", angle="eye_level", movement="slow_push_in",
  action="Krishna turns from the reins toward Arjuna and speaks calmly; Arjuna listens, bow in hand",
  sound="wind, distant drums",
  dialogue=[dict(speaker=KR, line="Where was dharma when Abhimanyu died alone? Now, Partha.", on_screen=True)]),
 dict(d=4, chars=[A], props=[], framing="medium_close", angle="low", movement="static",
  action="Arjuna draws a crescent-headed arrow glowing with golden light and releases it toward frame right",
  sound="a rising hum, then a thunderous release"),
 dict(d=6, chars=[K], props=[KC], framing="wide", angle="eye_level", movement="pull_out",
  action="In the setting sun Karna sinks to his knees against the sunken wheel and falls back still; a soft golden light rises from his chest up into the sun; the armies stand silent",
  sound="silence, a single conch shell far away"),
]
names = ["the_ring","arjuna_charges","karna_charges","arjuna_draws","karna_draws","arrow_storm","nagastra","the_wheel","now_partha","anjalika","sunset"]
for i,(s,n) in enumerate(zip(shots,names),1):
    p.put("shot", dict(id=f"shot_{i:02d}_{n}", scene="scene_001", order=i, duration=s["d"], characters=s["chars"],
      location=L, props=s["props"], framing=s["framing"], angle=s["angle"], movement=s["movement"],
      action=s["action"], sound=s["sound"], dialogue=s.get("dialogue", []), mode="first_frame"))
print("ok", len(shots), sum(s["d"] for s in shots), "s")
