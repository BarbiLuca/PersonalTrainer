# PersonalTrainer

Claude as the diet and training advisor of one person, grounded in their real
measurements, food diary and pantry.

## Recipes

**Chef**:
The agent that creates a Recipe on request, healthy and fitted to the person's diet.
_Avoid_: personal chef, cook

**Recipe**:
A dish the Chef proposes: ingredients with grams, preparation steps and values per
portion. Once the person approves it, it is kept as a Grocy recipe.
_Avoid_: dish (for the proposal), ricetta

**Grocy recipe**:
The stored form of an approved Recipe in the pantry: its ingredients linked to pantry
products. A record only, never used to take food off the stock.

**YAZIO recipe**:
A composite food of the YAZIO diary, created by the person in the app.
_Avoid_: Recipe (they are different things)

**Quality check**:
The review of a Recipe for technical mistakes and claims without scientific basis
(e.g. 1 g of gelatine to set 1 litre of milk).

**Nutrition check**:
The review of a Recipe's portion against the meal and the day it belongs to.
_Avoid_: Nutritionist analysis (the Nutritionist is the monthly diet review)
