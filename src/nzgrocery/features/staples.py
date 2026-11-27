"""Kiwi kitchen staples: the everyday items almost every NZ household keeps in.

Each group says which product names belong to it (include) and which look-alikes don't (exclude),
e.g. "milk" yes, "milk chocolate" and "coconut milk" no. Names are matched in lower case.
A product joins the FIRST group it matches, so more specific groups come first.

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


_SWEET = r"chocolate|choc\b|lolly|lollies|candy|biscuit|cookie|cake|bar\b|bars\b|ice ?cream|flavou?red"

STAPLES: list[StapleGroup] = [
    # Dairy and eggs
    StapleGroup("Plant-based milk", "Dairy & eggs", r"(?:coconut|almond|oat|soy|rice|cashew|macadamia|pea)\s*(?:milk|drink|beverage)|"
                r"\boat ?milk|\bsoy ?milk|plant[- ]based milk|coconut cream",
                rf"{_SWEET}|powder|yoghurt|ice|chips|shampoo|conditioner|body|wash|lotion|soap|cereal|biscuit", 12),
    StapleGroup("Milk", "Dairy & eggs", r"\bmilk\b",
                rf"{_SWEET}|coconut|almond|oat\b|oat milk|soy|rice milk|powder|condensed|evaporated|shake|"
                r"arrowroot|bottle|formula|toddler|infant|kids|custard|bread|buttermilk|goat|pet|cat|dog", 18),
    StapleGroup("Butter", "Dairy & eggs", r"\bbutter\b",
                rf"{_SWEET}|peanut|nut butter|buttermilk|chicken|beans|cashew|almond|garlic butter|popcorn|shea|body", 10),
    StapleGroup("Cheese", "Dairy & eggs", r"\bcheese\b|cheddar|\bedam\b|colby|mozzarella|parmesan|feta",
                rf"{_SWEET}|cream cheese|cracker|snack|pizza|cheesecake|macaroni|sauce|toastie|pie\b|scone|twist|ball", 16),
    StapleGroup("Yoghurt", "Dairy & eggs", r"yogh?urt",
                rf"{_SWEET}|coated|raisin|dog|cat|bites|drops|tube", 10),
    StapleGroup("Cream & sour cream", "Dairy & eggs", r"\bcream\b",
                rf"{_SWEET}|ice|cheese|sunscreen|moistur|hand|face|body|shaving|soup|corn|crackers|biscuits|filled|"
                r"cream of|creamy|whip.*spray|eclair|puff", 6),
    StapleGroup("Eggs", "Dairy & eggs", r"\beggs?\b",
                rf"{_SWEET}|easter|creme|cadbury|kinder|surprise|noodle|replacer|mayo|custard|pasta|plant|eggplant", 14),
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
                r"puffs|cereal|crisp|risotto kit|seasoning|bites|{_SWEET}", 12),
    StapleGroup("Pasta & noodles", "Pantry", r"pasta|spaghetti|penne|fettuccine|macaroni|lasagne|fusilli|"
                r"spirals|noodles?|ramen",
                r"sauce|soup|salad|meal|kit|bake|cup\b|snack|cheese|pot\b", 14),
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
                r"sauce|salt ?& ?vinegar|salted|cookies?|caramel|grinder refill set", 14),
    StapleGroup("Cooking oil", "Pantry", r"\boil\b|olive oil|canola|rice bran oil|sunflower oil",
                r"tuna|sardine|in oil|fish oil|essential|body|baby|massage|hair|engine|motor|spray tan|lamp|capsule", 10),
    StapleGroup("Canned tomatoes & beans", "Pantry", r"tomatoes|baked beans|kidney beans|chickpeas|"
                r"black beans|lentils|spaghetti in|tomato paste",
                r"fresh|truss|cherry|grape|roma|loose|kg\b|sauce|soup|chips|crackers|salsa", 14),
    StapleGroup("Canned fish", "Pantry", r"tuna|salmon|sardines|mackerel",
                r"fresh|fillet|cat|dog|pet|sushi|smoked salmon|frozen|kg\b|portion", 10),
    StapleGroup("Spreads", "Pantry", r"peanut butter|\bjam\b|\bhoney\b|marmite|vegemite|nutella|marmalade",
                rf"chocolate bar|biscuit|cookie|bar\b|bars\b|ice cream|lolly|cereal|chicken|soy|mustard|"
                r"cough|lozenge|throat|face|hand", 14),
    StapleGroup("Sauces & stock", "Pantry", r"tomato sauce|tomato ketchup|soy sauce|\bstock\b|gravy|"
                r"mayonnaise|\bmayo\b|vinegar|bbq sauce|sweet chilli",
                r"chips|crisps|crackers|noodles|salt ?& ?vinegar|pot\b|cubes? holder", 14),
    # Meat and fish
    StapleGroup("Mince", "Meat", r"\bmince\b", r"pie|pies|sausage|meal|dog|cat|pet|lasagne|plant|vegetarian", 10),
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


def _validate(groups: list[StapleGroup]) -> None:
    names = [g.name for g in groups]
    if len(names) != len(set(names)):
        raise ValueError("Two staple groups share a name.")
    for g in groups:
        re.compile(g.include), re.compile(g.exclude or "^$")


_validate(STAPLES)
TOTAL_TARGET = sum(g.target for g in STAPLES)


def match_staples(names: pd.Series, groups: list[StapleGroup] | None = None) -> pd.DataFrame:
    """For each product name: which staple group it belongs to (or none), and that group's aisle."""
    groups = groups or STAPLES
    t = names.fillna("").astype(str).str.lower()
    group = pd.Series(pd.NA, index=names.index, dtype="object")
    aisle = pd.Series(pd.NA, index=names.index, dtype="object")
    for g in groups:
        free = group.isna()
        hit = free & t.str.contains(g.include, regex=True)
        if g.exclude:
            hit &= ~t.str.contains(g.exclude, regex=True)
        group[hit] = g.name
        aisle[hit] = g.aisle
    return pd.DataFrame({"staple_group": group, "aisle": aisle}, index=names.index)
