"""Kiwi kitchen staples: the everyday items almost every NZ household keeps in.

Each group says which product names belong to it (include) and which look-alikes don't (exclude),
e.g. "milk" yes, "milk chocolate" and "coconut milk" no. Names are matched in lower case.
A product joins the FIRST group it matches, so more specific groups come first.

Version 2 (28 Nov 2026): names alone let in look-alikes that are sold everywhere (Milk & Honey body wash,
Doritos Cheese Supreme, roll-on deodorants, Banana Boat sunscreen). So each group also lists the grocer.nz
CATEGORIES it may come from (`categories`, a pattern matched against ALL of a product's category names).
A product must match its name rule AND sit in one of the group's categories. When category names aren't
available, the name rule is used alone.

`target` is the group's relative weight: the selection scales all targets so they add up to the list size
(500 by default), and hands any spare places from small groups to the others.
The selection itself (most widely stocked first) lives in analysis/staples.py.

This is version 1. Edit freely: add a group, change a target, or tighten an exclude,
then rebuild the list and save it as a new version (staples_v2...).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class StapleGroup:
    name: str
    aisle: str
    include: str
    exclude: str = ""
    target: int = 9
    categories: str = ""          # grocer.nz category names it may come from (lower case pattern)


_SWEET = r"chocolate|choc\b|lolly|lollies|candy|biscuit|cookie|cake|bar\b|bars\b|ice ?cream|flavou?red"

STAPLES: list[StapleGroup] = [
    # Dairy and eggs
    StapleGroup("Plant-based milk", "Dairy & eggs", r"(?:coconut|almond|oat|soy|rice|cashew|macadamia|pea)\s*(?:milk|drink|beverage)|"
                r"\boat ?milk|\bsoy ?milk|plant[- ]based milk|coconut cream",
                rf"{_SWEET}|powder|yoghurt|ice|chips|shampoo|conditioner|body|wash|lotion|soap|cereal|biscuit", 12),
    StapleGroup("Milk", "Dairy & eggs", r"\bmilk\b",
                rf"{_SWEET}|coconut|almond|oat\b|oat milk|soy|rice milk|powder|condensed|evaporated|shake|"
                r"arrowroot|bottle|formula|toddler|infant|kids|custard|bread|buttermilk|goat|pet|cat|dog|coffee|thistle|tea\b|"
                r"probiotic|yakult|dessert|body|hand wash|wash", 18),
    StapleGroup("Butter", "Dairy & eggs", r"\bbutter\b",
                rf"{_SWEET}|peanut|nut butter|buttermilk|chicken|beans|cashew|almond|garlic butter|popcorn|shea|body", 10),
    StapleGroup("Cheese", "Dairy & eggs", r"\bcheese\b|cheddar|\bedam\b|colby|mozzarella|parmesan|feta",
                rf"{_SWEET}|cream cheese|cracker|snack|pizza|cheesecake|macaroni|sauce|toastie|pie\b|scone|twist|ball|"
                r"sausage|corn chips|muffin|pasta bake", 16),
    StapleGroup("Yoghurt", "Dairy & eggs", r"yogh?urt",
                rf"{_SWEET}|coated|raisin|dog|cat|bites|drops|tube", 10),
    StapleGroup("Cream & sour cream", "Dairy & eggs", r"\bcream\b",
                rf"{_SWEET}|ice|cheese|sunscreen|moistur|hand|face|body|shaving|soup|corn|crackers|biscuits|filled|"
                r"cream of|creamy|whip.*spray|eclair|puff", 6),
    StapleGroup("Eggs", "Dairy & eggs", r"\beggs?\b",
                rf"{_SWEET}|easter|creme|cadbury|kinder|surprise|noodle|nodlle|replacer|mayo|custard|pasta|plant|eggplant|"
                r"fried rice|lice|pie\b|pastry", 14),
    # Bakery
    StapleGroup("Bread", "Bakery", r"\bbread\b|\bloaf\b|toast slice|sandwich",
                rf"{_SWEET}|crumbs|mix|maker|garlic bread|flour|banana bread|bread ?sticks|frozen|pudding|knife|bin\b", 20),
    StapleGroup("Wraps & rolls", "Bakery", r"\bwraps?\b|tortilla|\brolls?\b|\bbuns?\b|pita|naan",
                rf"{_SWEET}|spring roll|sausage roll|toilet|paper|foil|film|towel|lolly|sushi|cinnamon|hot cross", 8),
    # Pantry: baking
    StapleGroup("Flour", "Baking", r"\bflour\b", r"tortilla|bread\b|cornflour.*custard", 8),
    StapleGroup("Sugar", "Baking", r"\bsugar\b",
                rf"chocolate|lolly|candy|biscuit|cookie|cake|bar\b|sugar free|no added sugar|low sugar|zero sugar|"
                r"less sugar|reduced sugar|snap peas|scrub|drink|cola|soda|cereal|syrup|coated|donut|bun", 9),
    StapleGroup("Baking basics", "Baking", r"baking (?:powder|soda)|bicarbonate|\byeast\b|cocoa|vanilla|"
                r"golden syrup|icing sugar|chocolate chips|baking chips",
                r"drink|marmite|vegemite|vegetable yeast|ice cream|biscuit|cookie|yoghurt|milk\b", 12),
    # Pantry: staples
    StapleGroup("Rice", "Pantry", r"\brice\b",
                rf"crackers?|cakes?|snack|bubbles|bran|paper|noodle|milk|pudding|vinegar|wine|flour|chips|thins|"
                r"puffs|cereal|crisp|risotto kit|seasoning|bites|flavour mix|dog|cat\b|{_SWEET}", 12),
    StapleGroup("Pasta", "Pantry", r"pasta|spaghetti|penne|fettuccine|macaroni|lasagne|fusilli|spirals|rigati|"
                r"linguine|farfalle|orzo|elbows",
                r"sauce|soup|salad|meal|kit|bake|cup\b|snack|cheese|pot\b|baby|noodle|filled|ravioli|tortellini|"
                r"chicken|bacon|mozzarella|recipe base", 8),
    StapleGroup("Noodles", "Pantry", r"noodles?|ramen|udon|soba|vermicelli",
                r"sauce|soup|salad|meal kit|kit|cup\b|snack|pot\b|baby|pasta", 7),
    StapleGroup("Oats & cereal", "Pantry", r"rolled oats|\boats\b|porridge|weet-?bix|cornflakes|muesli|cereal",
                rf"bar\b|bars\b|biscuit|cookie|bites|milk\b|drink|slice|chocolate coated", 16),
    StapleGroup("Tea", "Pantry", r"\btea\b|tea bags",
                r"tea ?towel|iced tea|ice tea|kombucha|cake|light|tea ?light|cup|biscuit|tree|bags? of|infuser|"
                r"chai latte|kettle|pot\b|set\b", 12),
    StapleGroup("Coffee", "Pantry", r"coffee|espresso",
                rf"{_SWEET}|cup\b|cups\b|filter papers|machine|grinder|plunger|creamer|iced|cold brew|"
                r"liqueur|kahlua|scrub|mug", 16),
    StapleGroup("Biscuits & crackers", "Pantry", r"biscuits?|cookies?|crackers?|wine biscuits|arrowroot|"
                r"gingernut|tim ?tam|krispie|toffee pops|chocolate chip",
                r"dog|cat|pet\b|teething|baby|cheese ?cake|ice cream|crumb|base|treat", 22),
    StapleGroup("Salt, pepper & spices", "Pantry", r"\bsalt\b|pepper|\bspice|cinnamon|cumin|paprika|turmeric|"
                r"mixed herbs|oregano|garlic powder|curry powder",
                r"chips|crisps|crackers|nuts|bath|epsom|bell pepper|capsicum|pepperoni|peppermint|steak|"
                r"sauce|salt ?& ?vinegar|salted|cookies?|caramel|grinder refill set|tuna|fish|fillets|ham\b|peanut|"
                r"stock|crispbread|soup|baby|jalapeno|nacho", 14),
    StapleGroup("Cooking oil", "Pantry", r"\boil\b|olive oil|canola|rice bran oil|sunflower oil",
                r"tuna|sardine|in oil|fish oil|essential|body|baby|massage|hair|engine|motor|spray tan|lamp|capsule", 10),
    StapleGroup("Canned tomatoes & beans", "Pantry", r"tomatoes|baked beans|kidney beans|chickpeas|"
                r"black beans|lentils|spaghetti in|tomato paste",
                r"fresh|truss|cherry|grape|roma|loose|kg\b|sauce|soup|chips|crackers|salsa", 14),
    StapleGroup("Canned fish", "Pantry", r"tuna|salmon|sardines|mackerel",
                r"fresh|fillet|cat|dog|pet|sushi|smoked salmon|frozen|kg\b|portion", 10),
    StapleGroup("Spreads", "Pantry", r"peanut butter|\bjam\b|\bhoney\b|marmite|vegemite|nutella|marmalade",
                rf"chocolate bar|biscuit|cookie|bar\b|bars\b|ice cream|lolly|cereal|chicken|soy|mustard|"
                r"cough|lozenge|throat|face|hand|ham\b|sausage|body|wash|syrup|nougat", 14),
    StapleGroup("Sauces & stock", "Pantry", r"tomato sauce|tomato ketchup|soy sauce|\bstock\b|gravy|"
                r"mayonnaise|\bmayo\b|vinegar|bbq sauce|sweet chilli",
                r"chips|crisps|crackers|noodles|salt ?& ?vinegar|pot\b|cubes? holder", 14),
    # Meat and fish
    StapleGroup("Mince", "Meat", r"\bmince\b", r"pie|pies|sausage|meal|dog|cat|pet|lasagne|plant|vegetarian|fruit|"
                r"savouries|simmer|recipe base", 10),
    StapleGroup("Chicken", "Meat", r"chicken", r"soup|stock|noodle|flavou?r|chips|crisps|crackers|salt|pie|pies|"
                r"sauce|dog|cat|pet|nuggets? sauce|spice|seasoning|gravy|instant|cup", 14),
    StapleGroup("Sausages & bacon", "Meat", r"sausages?|\bbacon\b|saveloys?|cheerios|frankfurters?|\bham\b",
                r"roll|rolls|pie|pizza|chips|crisps|flavou?r|dog|cat|pet|plant|vegetarian|bits|seasoning", 12),
    StapleGroup("Beef, lamb & pork", "Meat", r"\bbeef\b|\blamb\b|\bpork\b|\bsteak\b|chops?\b|roast",
                r"stock|soup|noodle|flavou?r|chips|crisps|pie|pies|jerky|dog|cat|pet|gravy|sauce|seasoning|"
                r"roasted|coffee|nuts|vegetables|potato|kumara|pumpkin|spice", 14),
    # Produce
    StapleGroup("Bananas", "Produce", r"banana", rf"{_SWEET}|bread|chips|dried|smoothie|baby|pouch|muffin|lolly", 5),
    StapleGroup("Apples & pears", "Produce", r"\bapples?\b|\bpears?\b",
                r"juice|sauce|cider|chips|dried|pie|crumble|baby|pouch|bar\b|snack|vinegar|puree|cake|lolly|"
                r"syrup|jelly|drink|flavou?r|candle|scent|shampoo|body|wash", 12),
    StapleGroup("Citrus & kiwifruit", "Produce", r"oranges?\b|mandarins?|lemons?\b|limes?\b|kiwifruit|kiwi fruit",
                r"juice|drink|cordial|lolly|candy|cake|tart|flavou?r|curd|soda|dish|wash|cleaner|spray|tea\b|"
                r"water\b|biscuit|yoghurt", 10),
    StapleGroup("Potatoes & kumara", "Produce", r"potato(?:es)?|kumara",
                r"chips|crisps|wedges|fries|hash|salad|mash|frozen|gems|flour|starch|bake|soup|crackers", 10),
    StapleGroup("Onions & garlic", "Produce", r"\bonions?\b|\bgarlic\b|shallots?",
                r"rings|chips|crisps|soup|powder|salt|sauce|dip|flakes|bread|butter|pickled|relish|crackers|"
                r"seasoning|granules|minced|paste|crushed", 8),
    StapleGroup("Carrots, pumpkin & roots", "Produce", r"carrots?|pumpkin|parsnip|beetroot",
                r"cake|soup|juice|baby food|pouch|canned|seeds|frozen|chips|muffin|dip|pickled", 8),
    StapleGroup("Tomatoes & salad veg", "Produce", r"tomato(?:es)?\b|cucumber|lettuce|capsicum|salad",
                r"sauce|soup|paste|canned|chopped|diced|puree|ketchup|chips|crackers|dressing|kit|cream|tin|"
                r"sun ?dried|relish|pasta|cheese|chicken|potato salad|coleslaw|dried|seeds|oil|spinach", 10),
    StapleGroup("Greens & brassicas", "Produce", r"broccoli|cabbage|cauliflower|spinach|silverbeet|kale|"
                r"courgette|beans fresh|green beans",
                r"frozen|soup|chips|cheese|bake|pie|canned|baked beans|smoothie|powder|pasta|gnocchi|rice", 8),
    StapleGroup("Avocados & other fruit", "Produce", r"avocados?|grapes|strawberr|blueberr|melon|"
                r"pineapple|peaches|nectarines|plums",
                r"juice|drink|dried|jam|yoghurt|frozen|canned|lolly|flavou?r|chips|bar\b|cereal|cake|muffin|"
                r"oil|smoothie|tinned|in juice|in syrup|jelly|cordial|soda|water\b", 8),
    # Frozen
    StapleGroup("Frozen veg", "Frozen", r"frozen (?:peas|mixed|veg|corn|beans|broccoli)|\bpeas\b|mixed vege",
                r"crisps|snack|chips|soup|chickpeas|pea protein|split peas|wasabi", 8),
]


# Which grocer.nz categories each group may come from. Patterns are matched (lower case) against every category
# a product sits in, joined with " | ". Built from the categories seen in the first staples review (28 Nov 2026);
# check notebook 06's category check after any change.
CATEGORY_RULES = {
    "Plant-based milk": r"milk|dairy free|dairy & lactose free|coconut cream",
    "Milk": r"fresh milk|long life milk|dairy & lactose free|lactose free",
    "Butter": r"butter & spreads|^butter|\| butter|dairy & lactose free",
    "Cheese": r"cheese(?! ?cake)",
    "Yoghurt": r"yogh?urt",
    "Cream & sour cream": r"sour cream|cr[eè]me fra[iî]che|reduced cream|fresh cream|^cream|\| cream",
    "Eggs": r"\beggs\b",
    "Bread": r"bread \(sliced\)|sliced bread|white bread|wholemeal|grain & seeded|rye|sourdough|fruit bread|^bread|\| bread",
    "Wraps & rolls": r"wraps|flat ?breads?|rolls|buns|bagels|pita",
    "Flour": r"\bflour",
    "Sugar": r"sugar & sweeteners|^sugar|\| sugar|icing",
    "Baking basics": r"yeast & raising|cooking chocolate & cocoa|baking|icing & decorating|flavouring|essence|syrup",
    "Rice": r"^rice|\| rice|rice & grains|grains",
    "Pasta": r"pasta(?! sauce)(?! meals)|^dried|\\| dried",
    "Noodles": r"noodle",
    "Oats & cereal": r"cereal|muesli|oats|porridge|breakfast",
    "Tea": r"\btea\b|teas\b",
    "Coffee": r"coffee",
    "Biscuits & crackers": r"biscuits|cookies|crackers",
    "Salt, pepper & spices": r"salt, pepper|herbs & spices|spices|seasoning",
    "Cooking oil": r"(?<!scalp )\boil\b|oils\b|cooking oil",
    "Canned tomatoes & beans": r"canned|tinned|baked beans|beans & legumes|legumes|tomato paste|tomatoes, cucumber|pasta sauce",
    "Canned fish": r"canned tuna|canned fish|canned seafood|tuna & seafood|canned salmon",
    "Spreads": r"jam|marmalade|honey|nut spreads|marmite|vegemite|savoury spreads|sweet spreads",
    "Sauces & stock": r"\bstock\b|gravy|vinegar|soy & asian|mayonnaise|tomato & table sauces|table sauces|sauces",
    "Mince": r"mince",
    "Chicken": r"whole chicken|chicken pieces|free range chicken|chicken breast|chicken thigh|^chicken|\| chicken|poultry",
    "Sausages & bacon": r"sausages|bacon|ham & shaved meat|shaved meat|deli meats",
    "Beef, lamb & pork": r"\bbeef\b|\blamb\b|\bpork\b|steak|roasts?\b|chops",
    "Bananas": r"banana",
    "Apples & pears": r"\bapples\b|\bpears\b",
    "Citrus & kiwifruit": r"citrus|oranges|mandarins|lemons|limes|kiwifruit",
    "Potatoes & kumara": r"potato & kumara|potatoes|kumara",
    "Onions & garlic": r"onions|garlic|leeks",
    "Carrots, pumpkin & roots": r"carrots|root vegetables|pumpkin|squash|beetroot",
    "Tomatoes & salad veg": r"tomatoes, cucumber|lettuce|salad leaves|cucumber|capsicum",
    "Greens & brassicas": r"broccoli|cauliflower|cabbage|leafy greens|spinach|eggplant & courgette|courgette|beans & peas",
    "Avocados & other fruit": r"avocado|grapes|berries|pineapple|mango|melons?|stone fruit|tropical fruit|fresh fruit",
    "Frozen veg": r"frozen vegetables|mixed vegetables|frozen peas|other frozen vegetables|frozen veg",
}


# Extra look-alikes found in the v2 review (28 Nov 2026; the list built with these is v3): mostly processed or snack versions of fresh foods,
# which are sold everywhere and so crowd out the plain staples. Added to each group's exclude rule.
EXTRA_EXCLUDES = {
    "Milk": r"breakfast drink|brekkie",
    "Baking basics": r"cake mix|cupcake|frosting|\bcakes?\b",
    "Canned tomatoes & beans": r"\bmeals?\b|snack|plate up",
    "Canned fish": r"crackers",
    "Chicken": r"tenders?|nuggets?|burgers?|karaage|bites|kievs?|canned|\bcan\b|mayo|meal maker|shredded|teriyaki|"
               r"southern|louisiana|nashville|crumbed|korean|tempura|chunks",
    "Beef, lamb & pork": r"biltong|jerky|sticks?\b|snacks?|casserole|sweet & sour|recipe base|meatballs?|turkey|kebab|"
                         r"on the menu|honey mustard|stir ?fry",
    "Apples & pears": r"paste|tart|\bcan\b|diced|sliced|quarters|puree|sauce",
    "Citrus & kiwifruit": r"jerky|snack|flats",
    "Potatoes & kumara": r"\bdip\b|gratin|roasties|mash",
    "Onions & garlic": r"naan|roti|\bmeal\b|fine onion|powder",
    "Tomatoes & salad veg": r"\bcan\b|canned|passata|\btin\b|wraps?|providore|thick tomato juice|in juice",
    "Greens & brassicas": r"kimchi|\bkit\b|medley",
    "Avocados & other fruit": r"sauce|pizza|baked|ready to eat|nibblish|snack|dessert|cream cheese|puffs|\brice\b",
    # found in the v3 review (28 Nov 2026), list v4
    "Sugar": r"substitute|sweetener|stevia|monk fruit|replac",
}
_V4_MORE = {
    "Chicken": r"chipees|cordon bleu|recipe base|ready to eat|\bmeals?\b|crunchy|crispy|sliced|shaved|kebab|"
               r"quick cook|chargrill|medley|fixx",
    "Beef, lamb & pork": r"chicken|rissoles?|patt(?:y|ies)|burger|sausage rolls?|shaved|wafer",
    "Greens & brassicas": r"bites|crispy",
    "Potatoes & kumara": r"roasters|southern|style",
    "Onions & garlic": r"marinated",
}
# found in the v4 review (28 Nov 2026), list v5
_V5_MORE = {
    "Chicken": r"wraps?|strips|bbq|\brub\b|maple|sage|hot roast|nibbles|memphis",
    "Beef, lamb & pork": r"crumbed|focaccia|ready meal|lasagne",
    "Butter": r"nuttelex|plant|alternative|margarine",
    "Yoghurt": r"plum|doris|\bbase\b|easiyo",
    "Rice": r"vegetables|quinoa",
    "Avocados & other fruit": r"flats",
}
for _more in (_V4_MORE, _V5_MORE):
    for _k, _v in _more.items():
        EXTRA_EXCLUDES[_k] = "|".join(x for x in [EXTRA_EXCLUDES.get(_k, ""), _v] if x)
# Plain versions only (Smita, 28 Nov 2026): where a plain version of a staple exists, flavoured versions are left
# out, so the list tracks the basic item (butter, not garlic butter). Instant noodles stay: nearly all are flavoured,
# and plain-only would leave just udon and egg noodles, which isn't what most people buy.
_FLAVOURS = r"garlic|herbs?\b|parsley|chives|chilli|jalape|smoked|smokey|caramelised|cranberry|truffle|pesto"
PLAIN_ONLY = {
    "Butter": _FLAVOURS + r"|finishing|cinnamon|honey",
    "Cheese": _FLAVOURS + r"|pepper|onion",
    "Bread": _FLAVOURS + r"|fruit|spicy|cheese|raisin|sultana",
    "Wraps & rolls": _FLAVOURS + r"|spinach|capsicum|tomato|cheese|filled|beetroot|turmeric",
    "Coffee": r"mocha|latte|caramel|vanilla|hazelnut|cafe menu|coffee mix|sachet|flat white|cappuccino|"
              r"chai|frapp|iced",
    "Yoghurt": r"strawberry|berry|berries|vanilla|apricot|fruit|kids|pouch|squeezie|mango|passionfruit|lemon|"
               r"honey|chocolate|caramel|peach|raspberry|blueberry|forest|coconut|feijoa|protein",
    "Rice": r"flavour|savoury|mexican|fried rice|tomato|chicken|basil|coconut|garlic|herb|cheese|chilli|lemon",
    "Canned fish": r"sensations|lemon|pepper|smoked|chilli|tomato|basil|flavou?r|mayo|curry|lime|garlic|herb|"
                   r"teriyaki|sweet",
    "Canned tomatoes & beans": r"flavoured|mexican|italian style|style|garlic|onion|herb|basil|pepper|chilli|"
                               r"savoury|sausages?|bacon",
    "Sausages & bacon": r"cheese|honey|chilli|garlic|herb|bbq|maple|spiced|apple",
    "Chicken": _FLAVOURS + r"|rosemary|honey|lemon|peri|tandoori|satay|butter chicken",
    "Beef, lamb & pork": _FLAVOURS + r"|honey|mint|rosemary|bbq|teriyaki|marinated",
}

# Per-brand limits inside a group, on top of the general brand limit (Smita, 28 Nov 2026: one Chesdale)
BRAND_LIMITS = {("Cheese", "chesdale"): 1}

# Tinned tomatoes and passata belong in the tinned group, not fresh salad veg
EXTRA_INCLUDES = {"Canned tomatoes & beans": r"passata|cherry tomatoes \d+g can|tomatoes in thick tomato juice"}


def _with_categories(groups: list[StapleGroup]) -> list[StapleGroup]:
    from dataclasses import replace
    out = []
    for g in groups:
        exclude = "|".join(x for x in [g.exclude, EXTRA_EXCLUDES.get(g.name, ""), PLAIN_ONLY.get(g.name, "")] if x)
        include = "|".join(x for x in [g.include, EXTRA_INCLUDES.get(g.name, "")] if x)
        if g.name == "Canned tomatoes & beans":   # "cherry" used to keep fresh cherry tomatoes out; the can rule does that now
            exclude = exclude.replace("|cherry|", "|")
        out.append(replace(g, categories=CATEGORY_RULES.get(g.name, g.categories), exclude=exclude, include=include))
    return out


STAPLES = _with_categories(STAPLES)


def _validate(groups: list[StapleGroup]) -> None:
    names = [g.name for g in groups]
    if len(names) != len(set(names)):
        raise ValueError("Two staple groups share a name.")
    for g in groups:
        re.compile(g.include), re.compile(g.exclude or "^$"), re.compile(g.categories or "^$")


_validate(STAPLES)
TOTAL_TARGET = sum(g.target for g in STAPLES)


def match_staples(names: pd.Series, groups: list[StapleGroup] | None = None,
                  categories: pd.Series | None = None) -> pd.DataFrame:
    """For each product: which staple group it belongs to (or none), and that group's aisle.

    names:      product names.
    categories: optional, all of each product's grocer.nz category names joined with " | ". When given,
                a product must also sit in one of its group's categories.
    """
    groups = groups or STAPLES
    t = names.fillna("").astype(str).str.lower()
    cats = categories.fillna("").astype(str).str.lower() if categories is not None else None
    group = pd.Series(pd.NA, index=names.index, dtype="object")
    aisle = pd.Series(pd.NA, index=names.index, dtype="object")
    for g in groups:
        free = group.isna()
        hit = free & t.str.contains(g.include, regex=True)
        if g.exclude:
            hit &= ~t.str.contains(g.exclude, regex=True)
        if cats is not None and g.categories:
            hit &= cats.str.contains(g.categories, regex=True)
        group[hit] = g.name
        aisle[hit] = g.aisle
    return pd.DataFrame({"staple_group": group, "aisle": aisle}, index=names.index)
