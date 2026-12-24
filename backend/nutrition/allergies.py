"""
NutriAI — Allergy filter
Every place that suggests food must go through allowed_foods().

Key design decisions:
  - The CSV only flags nuts, dairy, gluten and egg, so FOOD_ALLERGENS below lists
    what each dish usually contains (or is often cooked/served with).
  - A food that is not in the table is UNKNOWN and is never suggested to someone
    with an allergy. The same goes for an allergy we cannot understand: nothing
    is suggested until it is reworded, instead of quietly ignoring it.
  - The assistant's replies are free text, so named_in_reply() looks for the allergen
    words and dish names listed here. It cannot recognise a dish that is not listed.
  - The table is based on typical recipes. It is a help, NOT a medical guarantee.
"""
import re
import string
import unicodedata

# ── Words a user may type → allergen ─────────────────────────────────────────
# Singular, lower case. A word may appear under more than one allergen.
ALLERGY_WORDS = {
    'nuts':      'nut peanut groundnut almond cashew walnut pistachio hazelnut pecan macadamia '
                 'badam kaju okhar pista legume',
    'dairy':     'dairy milk lactose casein whey cheese butter ghee paneer curd yogurt yoghurt cream dudh dahi',
    'gluten':    'gluten wheat barley rye maida atta semolina suji celiac coeliac',
    'egg':       'egg anda',
    'soy':       'soy soya soybean tofu bhatmas bean legume',
    'sesame':    'sesame til',
    'fish':      'fish tuna salmon seafood machha',
    'shellfish': 'shellfish prawn shrimp crab lobster crustacean mollusc mollusk seafood',
    'mustard':   'mustard tori',
    'legumes':   'legume lentil pulse dal bean pea chickpea chana rajma besan',
}

# Words that add nothing on their own: "severe nut allergy", "tree nuts", "cow's milk"
FILLER_WORDS = set(
    'a all allergen allergic allergy am an and any cow disease flour food free have i intolerance '
    'intolerant mild no oil of or product raw seed sensitive sensitivity severe the to tree'.split())

NO_ALLERGY = {'no', 'none', 'nil', 'na', 'n a', 'nothing', 'no allergy', 'no known allergy', 'not allergic'}

# ── What each food usually contains ──────────────────────────────────────────
# '' = we looked at it and expect none of the allergens above.
FOOD_ALLERGENS = {
    # Staples (dals are often tempered in ghee or mustard oil)
    'Dal Bhat':               'legumes dairy mustard',
    'Dhido':                  '',
    'Chiura':                 '',
    'Baji':                   '',
    'Plain Rice':             '',
    'Jeera Rice':             'dairy',
    'Pulao':                  'nuts dairy legumes',
    'Masoor Dal Cooked':      'legumes dairy mustard',
    'Mung Dal Cooked':        'legumes dairy mustard',
    'Chana Dal Cooked':       'legumes dairy mustard',
    'Rajma Cooked':           'legumes dairy mustard',
    'Kwati':                  'legumes soy dairy mustard',
    'Samay Baji':             'egg soy legumes nuts fish mustard sesame',
    # Breads
    'Puri':                   'gluten',
    'Roti':                   'gluten dairy',
    'Tornak':                 'gluten',
    'Naan':                   'gluten dairy egg',
    # Snacks (momo counts the achar it is served with; samosa and nimki dough is often made with ghee)
    'Buff Momo':              'gluten soy sesame nuts mustard',
    'Chicken Momo':           'gluten soy sesame nuts mustard',
    'Veg Momo':               'gluten soy sesame nuts dairy mustard',
    'Fried Buff Momo':        'gluten soy sesame nuts mustard',
    'Chatamari':              'egg mustard',
    'Bara':                   'legumes egg mustard',
    'Sel Roti':               'dairy',
    'Yomari':                 'nuts dairy sesame',
    'Lakhamari':              'dairy gluten legumes',
    'Samosa':                 'gluten legumes nuts dairy mustard',
    'Pakoda':                 'gluten legumes mustard',
    'Aloo Chop':              'gluten legumes mustard',
    'Phuraula':               'legumes mustard',
    'Khajuri':                'gluten dairy',
    'Nimki':                  'gluten dairy',
    'Pani Puri':              'gluten legumes',
    'Chana Chatpate':         'nuts legumes mustard gluten',
    # Curries and vegetables (usually cooked in mustard oil)
    'Aloo Tama':              'mustard legumes',
    'Gundruk ko Jhol':        'mustard soy',
    'Rayo ko Saag':           'mustard',
    'Cauliflower Tarkari':    'mustard',
    'Aloo Gobi':              'mustard',
    'Mixed Vegetable Tarkari': 'mustard legumes',
    'Mushroom Curry':         'mustard',
    'Paneer Curry':           'dairy mustard nuts',
    'Chana Masala':           'legumes mustard',
    'Aloo Kerau':             'legumes mustard',
    'Tama Aloo':              'mustard legumes',
    'Kerau Paneer':           'dairy legumes mustard nuts',
    'Mula ko Tarkari':        'mustard',
    'Farsi ko Tarkari':       'mustard',
    'Karela ko Tarkari':      'mustard',
    'Bhindi ko Tarkari':      'mustard',
    'Lauka ko Tarkari':       'mustard',
    'Iskus ko Tarkari':       'mustard',
    # Meat, fish and egg dishes
    'Sekuwa':                 'mustard dairy',
    'Choila':                 'mustard',
    'Sukuti':                 'mustard',
    'Buff Curry':             'mustard',
    'Chicken Curry':          'mustard',
    'Mutton Curry':           'mustard',
    'Fish Curry':             'fish mustard',
    'Egg Curry':              'egg mustard',
    'Kukhura ko Jhol':        'mustard',
    'Sungur ko Masu':         'mustard',
    'Bhutun':                 'mustard',
    'Kachila':                'mustard',
    # Sweets
    'Juju Dhau':              'dairy',
    'Kheer':                  'dairy nuts',
    'Sikarni':                'dairy nuts',
    'Haluwa':                 'gluten dairy nuts',
    'Rasbari':                'dairy gluten',
    'Laddoo':                 'dairy nuts legumes',
    'Barfi':                  'dairy nuts',
    'Peda':                   'dairy nuts',
    'Lal Mohan':              'gluten dairy',
    'Jeri':                   'gluten dairy legumes',
    # Drinks (home-brewed ones may be started or made with wheat or barley)
    'Chiya':                  'dairy',
    'Masala Tea':             'dairy',
    'Lassi':                  'dairy nuts',
    'Chhyang':                'gluten',
    'Lemon Water':            '',
    'Raksi':                  'gluten',
    'Tongba':                 'gluten',
    # Pickles
    'Tomato Achar':           'mustard sesame',
    'Mula ko Achar':          'mustard sesame',
    'Til ko Achar':           'sesame mustard',
    'Lapsi ko Achar':         'mustard',
    'Gundruk ko Achar':       'mustard soy',
    'Kakro ko Achar':         'sesame mustard',
    'Aam ko Achar':           'mustard',
    # Basic ingredients
    'White Rice':             '',
    'Brown Rice':             '',
    'Masoor Dal':             'legumes',
    'Mung Dal':               'legumes',
    'Mustard Oil':            'mustard',
    'Ghee':                   'dairy',
    'Paneer':                 'dairy',
    'Egg':                    'egg',
    'Chicken Breast':         '',
    'Buff Meat':              '',
    'Onion':                  '',
    'Garlic':                 '',
    # International
    'Pizza':                  'dairy gluten soy',
    'Burger':                 'dairy gluten egg soy sesame mustard',
    'Pasta':                  'gluten egg',
    'Fried Rice':             'egg soy gluten',
    'Chow Mein':              'gluten egg soy',
    'Sandwich':               'dairy gluten egg soy sesame mustard',
    'French Fries':           'gluten',
    'Ice Cream':              'dairy egg nuts',
    'Chocolate':              'dairy nuts soy gluten',
    'Apple Juice':            '',
    'Cola':                   '',
    'Green Salad':            '',
    'Oatmeal':                'gluten',
    'Yogurt':                 'dairy',
    'Toast':                  'gluten dairy soy',
    'Pancake':                'dairy gluten egg soy',
    'Waffle':                 'dairy gluten egg soy',
}

# ── Names the assistant may use that are not in the food table ───────────────
# Dishes named without saying which kind, and everyday foods made with an allergen.
REPLY_WORDS = {
    'momo':       'gluten soy sesame nuts dairy mustard',
    'dumpling':   'gluten soy sesame nuts dairy mustard',
    'dal':        'legumes dairy mustard',
    'daal':       'legumes dairy mustard',
    'dhal':       'legumes dairy mustard',
    'achar':      'mustard sesame soy',
    'pickle':     'mustard sesame soy',
    'chutney':    'mustard sesame soy nuts',
    'curry':      'mustard',
    'tarkari':    'mustard',
    'saag':       'mustard',
    'chatpate':   'nuts legumes mustard gluten',
    'bread':      'gluten dairy soy',
    'chapati':    'gluten dairy',
    'paratha':    'gluten dairy',
    'noodle':     'gluten egg soy',
    'thukpa':     'gluten egg soy',
    'soy sauce':  'soy gluten',
    'biscuit':    'gluten dairy egg',
    'cake':       'gluten dairy egg',
    'omelette':   'egg dairy',
    'omelet':     'egg dairy',
    'mayonnaise': 'egg mustard',
    'mayo':       'egg mustard',
    'mohi':       'dairy',
    'buttermilk': 'dairy',
    'doodh':      'dairy',
    'gheu':       'dairy',
    'tahini':     'sesame',
    'hummus':     'legumes sesame',
    'sprout':     'legumes soy',
    # Nepali script (the dishes in the database also have their own Nepali names)
    'मम':         'gluten soy sesame nuts dairy mustard',
    'मोमो':       'gluten soy sesame nuts dairy mustard',
    'दाल':        'legumes dairy mustard',
    'अचार':       'mustard sesame soy',
    'तरकारी':     'mustard',
    'साग':        'mustard',
    'बदाम':       'nuts',
    'काजु':       'nuts',
    'काजू':       'nuts',
    'ओखर':        'nuts',
    'पिस्ता':     'nuts',
    'दूध':        'dairy',
    'दुध':        'dairy',
    'दही':        'dairy',
    'घिउ':        'dairy',
    'पनीर':       'dairy',
    'मही':        'dairy',
    'गहुँ':       'gluten',
    'मैदा':       'gluten',
    'सुजी':       'gluten',
    'अण्डा':      'egg',
    'अंडा':       'egg',
    'भटमास':      'soy',
    'तिल':        'sesame',
    'माछा':       'fish',
    'झिंगे':      'shellfish',
    'तोरी':       'mustard',
    'चना':        'legumes',
    'केराउ':      'legumes',
    'सिमी':       'legumes',
    'बोडी':       'legumes',
}

# English plurals, and the Nepali endings that are written joined to the noun
WORD_ENDINGS = '(?:s|es|हरू|हरु|को|का|मा|लाई|ले|सँग|बाट|सहित)*'


def _words(text):
    """Lower-case words with plurals removed: "Nuts, Lentils" -> ['nut', 'lentil']"""
    known = FILLER_WORDS.union(*(words.split() for words in ALLERGY_WORDS.values()))
    text = unicodedata.normalize('NFKC', text).lower().replace("'", '').replace('’', '')
    result = []
    for word in re.split(r'[\s%s]+' % re.escape(string.punctuation), text):
        if not word:
            continue
        for singular in (word, re.sub('s$', '', word), re.sub('es$', '', word), re.sub('ies$', 'y', word)):
            if singular in known:
                word = singular
                break
        result.append(word)
    return result


def read_allergies(text):
    """
    Returns (allergens, not_understood) for the free-text profile field.
    not_understood keeps the user's own wording so it can be shown back.
    """
    text = text or ''
    allergens, not_understood = set(), []
    if ' '.join(_words(text)) in NO_ALLERGY:
        return allergens, not_understood

    for phrase in re.split(r'[,;/\n]', text):
        words = _words(phrase)
        if not words or ' '.join(words) in NO_ALLERGY:
            continue
        found = [{a for a, names in ALLERGY_WORDS.items() if w in names.split()}
                 for w in words if w not in FILLER_WORDS]
        # Every word must be understood: "peanut and kiwi" is not just peanut
        if not found or not all(found):
            not_understood.append(phrase.strip())
        for match in found:
            allergens |= match
    return allergens, not_understood


def food_allergens(food):
    """Set of allergens in a food, or None when we do not know."""
    if food.name not in FOOD_ALLERGENS:
        return None
    allergens = set(FOOD_ALLERGENS[food.name].split())
    for name, flag in (('nuts', food.contains_nuts), ('dairy', food.contains_dairy),
                       ('gluten', food.contains_gluten), ('egg', food.contains_egg)):
        if flag:
            allergens.add(name)
    return allergens


def allowed_foods(foods, allergies_text):
    """Hard exclusion. Unknown food or unknown allergy = not allowed."""
    allergens, not_understood = read_allergies(allergies_text)
    if not_understood:
        return []
    if not allergens:
        return list(foods)
    allowed = []
    for food in foods:
        contains = food_allergens(food)
        if contains is not None and not contains & allergens:
            allowed.append(food)
    return allowed


def _plain(text):
    """Lower case, with everything except letters, vowel signs and digits as a space."""
    text = ''.join(c for c in unicodedata.normalize('NFKC', text).lower() if unicodedata.category(c) != 'Cf')
    return ' '.join(''.join(c if unicodedata.category(c)[0] in 'LMN' else ' ' for c in text).split())


def named_in_reply(reply, foods, allergens):
    """
    Foods and allergens named in the assistant's reply, out of `foods` (the ones the
    user should not have) and the words that stand for the user's `allergens`.
    """
    names = {word: None for allergen in allergens for word in ALLERGY_WORDS[allergen].split()}
    names.update({word: None for word, contains in REPLY_WORDS.items() if allergens & set(contains.split())})
    for food in foods:
        for name in (food.name, food.name_nepali):
            if _plain(name):
                names[_plain(name)] = food.name

    # "gluten-free" does not suggest gluten
    text = f" {_plain(re.sub(r'[a-z]+[-‐‑]free', ' ', reply, flags=re.IGNORECASE))} "
    found = []
    # Longest first, and each match is taken out: "Fried Buff Momo" is not also "momo"
    for name in sorted(names, key=len, reverse=True):
        # "samaybaji" is the same dish as "samay baji", and "curries" as "curry"
        pattern = re.sub('y$', '(?:y|ie)', name).replace(' ', ' ?')
        match = re.search(f'(?<= ){pattern}{WORD_ENDINGS}(?= )', text)
        if match:
            found.append(names[name] or match.group())
            text = re.sub(f'(?<= ){pattern}{WORD_ENDINGS}(?= )', '.', text)
    return list(dict.fromkeys(found))


def allergy_check(allergies_text):
    """What the interface needs to tell the user what was and was not checked."""
    allergens, not_understood = read_allergies(allergies_text)
    return {
        'excluded': sorted(allergens),
        'not_understood': not_understood,
        'supported': list(ALLERGY_WORDS),
    }
