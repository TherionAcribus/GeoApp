"""Tests du plugin chef : recette de Mike Worth (page Chef d'esolangs.org, domaine public) et
recettes écrites pour GeoApp."""

from plugins.testing import load_plugin_class, load_plugin_module

Plugin = load_plugin_class(__file__)
chef = load_plugin_module(__file__)

# esolangs.org, page « Chef » : le chef fait « world! », la sous-recette « Hello » et sert le tout.
HELLO_CAKE = """Hello World Cake with Chocolate sauce.

This prints hello world, while being tastier than Hello World Souffle.

Ingredients.
33 g chocolate chips
100 g butter
54 ml double cream
2 pinches baking powder
114 g sugar
111 ml beaten eggs
119 g flour
32 g cocoa powder
0 g cake mixture

Cooking time: 25 minutes.

Pre-heat oven to 180 degrees Celsius.

Method.
Put chocolate chips into the mixing bowl.
Put butter into the mixing bowl.
Put sugar into the mixing bowl.
Put beaten eggs into the mixing bowl.
Put flour into the mixing bowl.
Put baking powder into the mixing bowl.
Put cocoa  powder into the mixing bowl.
Stir the mixing bowl for 1 minute.
Combine double cream into the mixing bowl.
Stir the mixing bowl for 4 minutes.
Liquefy the contents of the mixing bowl.
Pour contents of the mixing bowl into the baking dish.
bake the cake mixture.
Wait until baked.
Serve with chocolate sauce.

chocolate sauce.

Ingredients.
111 g sugar
108 ml hot water
108 ml heated double cream
101 g dark chocolate
72 g milk chocolate

Method.
Clean the mixing bowl.
Put sugar into the mixing bowl.
Put hot water into the mixing bowl.
Put heated double cream into the mixing bowl.
dissolve the sugar.
agitate the sugar until dissolved.
Liquefy the dark chocolate.
Put dark chocolate into the mixing bowl.
Liquefy the milk chocolate.
Put milk chocolate into the mixing bowl.
Liquefy contents of the mixing bowl.
Pour contents of the mixing bowl into the baking dish.
Refrigerate for 1 hour.
"""

# Recette GeoApp : chaque caractère est un ingrédient liquide, empilé à l'envers.
CACHE_SOUP = """Cache Soup.

Ingredients.
78 ml leek broth
32 ml water
52 ml onion stock
56 ml carrot juice

Method.
Put carrot juice into the mixing bowl.
Put onion stock into the mixing bowl.
Put water into the mixing bowl.
Put leek broth into the mixing bowl.
Pour contents of the mixing bowl into the baking dish.

Serves 1.
"""

# Factorielle de la saisie : boucle « Knead … until kneaded », nombres secs.
FACTORIAL = """Fact Bread.

Ingredients.
1 g yeast
0 g flour

Method.
Take flour from refrigerator.
Put yeast into the mixing bowl.
Knead the flour.
Combine flour into the mixing bowl.
Knead the flour until kneaded.
Pour contents of the mixing bowl into the baking dish.

Serves 1.
"""


def run(text, **inputs):
    inputs["text"] = text
    return Plugin().execute(inputs)


def test_esolangs_hello_world_cake():
    meal, error, _ = chef.run(HELLO_CAKE)
    assert error is None and meal == ["Hello world!"]


def test_liquid_ingredients_and_loops():
    assert run(CACHE_SOUP)["results"][0]["text_output"] == "N 48"
    assert run(FACTORIAL, program_input="5")["results"][0]["text_output"] == "120"
    assert run(FACTORIAL, program_input="10")["results"][0]["text_output"] == "3628800"
    assert run(FACTORIAL)["status"] == "error"            # Take sans saisie


def test_bowl_operations():
    recipe = ("Ops.\n\nIngredients.\n10 g a\n3 g b\n5 ml c\n\nMethod.\nPut a into the mixing bowl.\n"
              "Divide b into the mixing bowl.\nPut b into the mixing bowl.\nPut c into the mixing bowl.\n"
              "Stir for 2 minutes.\nAdd dry ingredients to the 2nd mixing bowl.\n"
              "Fold a into the 2nd mixing bowl.\nPut a into the mixing bowl.\n"
              "Pour contents of the mixing bowl into the baking dish.\n\nServes 1.\n")
    # Bol : 10 -> 3 (10 // 3) ; puis 3, 5 (liquide) ; Stir 2 : le liquide du sommet descend au fond ;
    # sec : a + b = 13 dans le 2e bol, replié dans a puis remis au sommet. Service du sommet au fond.
    assert chef.run(recipe)[0] == ["13" + "3" + "3" + chr(5)]


def test_sous_chef_copies_and_serving():
    recipe = ("Copies.\n\nIngredients.\n0 g air\n\nMethod.\nPut air into the mixing bowl.\n"
              "Serve with sauce.\nPour contents of the mixing bowl into the baking dish.\n\nServes 1.\n\n"
              "Sauce.\n\nIngredients.\n1 g harissa\n\nMethod.\nAdd harissa into the mixing bowl.\n")
    assert chef.run(recipe)[0] == ["10"]       # sommet : la copie modifiée (1), dessous : l'original (0)


def test_verbs_and_generator():
    assert chef.same_verb("stir", "stirred") and chef.same_verb("carry", "carried")
    assert chef.same_verb("shake", "shaken") and not chef.same_verb("bake", "cooked")
    text = "N 48° 51.123 E 002° 17.456 !"
    result = run(text, mode="encode")
    assert result["status"] == "ok"
    assert run(result["results"][0]["text_output"])["results"][0]["text_output"] == text


def test_errors():
    assert run("Pas une recette.")["status"] == "error"
    broken = CACHE_SOUP.replace("Put water into the mixing bowl.", "Juggle water wildly into space.")
    assert run(broken)["status"] == "error"
