# First energy and protein target without diary history

Research for LB-91 (child of LB-87, onboarding a new person). Question: how to set a
first daily kcal and protein target for a new person (here: an adult woman, cardio
only, Garmin + YAZIO, no diary history) before `pt trend` has any data, and when the
measured balance can take over. Researched 2026-10-21; primary sources only (PubMed
abstracts, FAO/WHO/UNU and NASEM reports).

## Answers

1. **Mifflin-St Jeor (MSJ) error.** Best of the common equations, unbiased on average,
   but for one person it lands within ±10% of measured resting energy in about 70-87%
   of cases: 71% in 125 women of BMI 17-44 (error SD 153 kcal/d), 68% in 536 Belgian
   women (RMSE 173 kcal/d), 77% in normal-weight Italians, 87% in non-obese adults of
   both sexes. On a resting energy of ~1400 kcal/d, ±10% is ±140 kcal/d, and about
   one woman in four falls outside it. In young lean women every equation tested
   overestimated, and equation bias grows at low resting energy: lean towards the
   lower side, not a precise point.
2. **Activity factor from a short questionnaire.** Ask only about non-exercise life
   (job, commuting, steps) and map it to a *non-exercise* PAL (total energy / resting
   energy): mostly seated ≈ 1.4-1.5, on the feet part of the day ≈ 1.6, on the feet
   with physical work ≈ 1.7+ (FAO/WHO/UNU 2004 and NASEM 2023 bands). Add the
   exercise energy separately from the device (`active_kcal`), so the PAL must not
   include sport: that avoids counting it twice (FAO: 1 h/day of moderate-vigorous
   exercise alone raises PAL by ~0.20). Error: questionnaires rank people but do not
   measure them; NASEM's individual prediction error for adult women, activity
   category included, is ±241 kcal/d (1 SD). Device exercise kcal are not accurate for
   any consumer brand, and on average only ~72% of extra activity energy shows up in
   total expenditure (28% compensation): count device exercise kcal at a discount
   rather than at face value.
3. **Protein.** 1.2-1.6 g/kg body weight/day for a non-athlete adult in maintenance or
   a mild deficit (protein-in-weight-loss review, 1.2-1.6; ISSN position stand
   1.4-2.0 for exercising people; meta-regression breakpoint 1.62 g/kg, no extra lean
   mass gain above it). In an energy deficit a higher-protein diet keeps ~0.4 kg more
   fat-free mass and mitigates the resting-energy drop. The 2.3-3.1 g/kg figure is for
   resistance-trained people in deficit and does not apply. Protein's extra lean-mass
   gain is shown only with resistance training: with cardio only, "recomposition"
   means fat loss while preserving lean mass, not building it.
4. **Deficit and data needed.** Start at ~15-20% below estimated maintenance, at most
   ~500 kcal/d, aiming at ~0.5% of body weight per week: a 19% cut (0.7%/wk) kept and
   even added lean mass where a 30% cut (1%/wk) did not, and deficits above ~500 kcal/d
   blocked lean-mass gains with resistance training. Never under 1200 kcal/d for a
   woman (obesity guideline floor). The 500-750 kcal/d or 30% deficits of the
   obesity guideline are for people with obesity. Data: daily weigh-ins over **more
   than 28 days** are needed for a 95% CI below ±300 kcal/d on the energy estimate;
   so 2-3 weeks give a first check (gross errors only), 4+ weeks a usable number.
   Skip week 1 (glycogen and water), and for a menstruating woman compare the same
   cycle phase or span a full cycle. The diary side carries a systematic underreport
   (women: 16-20% on 24-h recalls) that more days do not remove.

## Evidence

### 1. Mifflin-St Jeor resting energy

- Equation (women): REE = 10·kg + 6.25·cm − 5·age − 161, derived on 498 adults (247
  women), 19-78 y, normal weight and obese; R² 0.71. Mifflin 1990, PMID 2305711,
  doi:10.1093/ajcn/51.2.241.
- Systematic review (Academy of Nutrition and Dietetics evidence team): MSJ predicted
  within 10% of measured in more non-obese and obese people than Harris-Benedict, Owen
  or WHO/FAO/UNU, with the narrowest error range; "noteworthy errors" remain for
  individuals. Frankenfield 2005, PMID 15883556, doi:10.1016/j.jada.2005.02.005.
- 130 adults (BMI 18.8-96.8): MSJ more than 10% off in 22% (Harris-Benedict 33%).
  Frankenfield 2003, PMID 12963943, doi:10.1016/s0002-8223(03)00982-9.
- 337 community-living adults: MSJ unbiased (95% CI −26 to +8 kcal/d); within 10% in
  82% overall, **87% non-obese vs 75% obese**. Frankenfield 2013, PMID 23631843,
  doi:10.1016/j.clnu.2013.03.022.
- 125 healthy women, BMI 17-44: MSJ bias 0 (SD 153) kcal/d; **71% within ±10%**;
  wide limits of agreement, negative bias slopes (overestimates low RMR,
  underestimates high RMR); "prediction errors in about one-third". Thom 2020,
  PMID 32595965, doi:10.1017/jns.2020.11.
- 536 women (18-71 y, BMI 18.5-50): MSJ **68% within ±10%**, bias −1.8%, RMSE
  173 kcal/d. Weijs & Vansant 2010, PMID 19853980, doi:10.1016/j.clnu.2009.09.009.
- 16,900 Italian adults: Henry and MSJ best; within 10% in **77% normal weight**, 80%
  overweight, 72/64/60% obesity classes 1/2/3. Bedogni 2019, PMID 29224893,
  doi:10.1016/j.clnu.2017.11.011.
- 47 young lean women (22.8 y, BMI 21.8): all six equations (MSJ included)
  overestimated measured RMR. Li 2010, PMID 20833995, doi:10.1080/07315724.2010.10719837.
- 45 perimenopausal women: MSJ mean difference −18.5 kcal/d (not significant), most
  accurate with Molnar. DelBiondo 2026, PMID 42012364, doi:10.1080/27697061.2026.2658497.
- Body-mass equations (MSJ included) less accurate in women and affected by activity
  level and body composition; fat-free-mass equations better. Prado-Nóvoa 2024,
  PMID 37843050, doi:10.1002/ajhb.24005.

### 2. Physical activity level from a questionnaire

- FAO/WHO/UNU 2004, *Human energy requirements*, §5.3 Table 5.3: sedentary or light
  activity lifestyle PAL 1.40-1.69; active or moderately active 1.70-1.99; vigorous
  2.00-2.40 (>2.40 hard to sustain). §5.3.2: one hour per day of moderate to vigorous
  exercise "can raise a person's average PAL from 1.55 ... to 1.75".
  https://www.fao.org/4/y5686e/y5686e07.htm
- NASEM 2023, *Dietary Reference Intakes for Energy*, ch. 7 (doi:10.17226/26818): adult
  PAL categories from quartiles of doubly-labelled-water (DLW) data: inactive
  1.0-<1.53 ("activities of daily living only"), low active 1.53-<1.69, active
  1.69-<1.85, very active 1.85-<2.5. The new EER equations take the category as
  input; standard error of the predicted value for women ≥19 y **241 kcal/d** (men
  342): about 68% of women lie within ±241, 95% within ±472 kcal/d. Citing Black 1996:
  PAL ~1.4 seated with little movement, ~1.6-1.7 some movement and little strenuous
  leisure, ~1.8-1.9 standing with much movement.
  https://www.nationalacademies.org/read/26818/chapter/9
- Two-question PAL (one on work, one on leisure) vs DLW: mean difference 0.004, SD
  of differences 0.172 PAL units, but only 9 subjects. Johansson & Westerterp 2008,
  PMID 18392036, doi:10.1038/ijo.2008.42. An SD of 0.17 PAL on a 1400 kcal resting
  energy is ±240 kcal/d, the same size as the NASEM error.
- Questionnaires "show a low reliability and validity but can be adequately applied
  as an activity-ranking instrument"; DLW is the reference. Westerterp 2009,
  PMID 19205725, doi:10.1007/s00421-009-1000-2.
- 187 studies: self-report vs direct measures correlate low-to-moderate, and
  self-report is sometimes higher, sometimes lower, so it cannot be corrected by a
  fixed factor. Prince 2008, PMID 18990237, doi:10.1186/1479-5868-5-56.
- Wearables: "for energy expenditure, no brand was accurate" (158 studies, Garmin
  included). Fuller 2020, PMID 32897239, doi:10.2196/18694. Wrist/arm monitors vary
  by activity type, large heterogeneity; heart rate + accelerometry reduces error.
  O'Driscoll 2020, PMID 30194221, doi:10.1136/bjsports-2018-099643.
- Energy compensation: in 1,754 adults with DLW, only **~72%** of extra activity
  energy translates into extra total expenditure (28% compensated by a lower basal
  expenditure), more in people with more body fat. Careau 2021, PMID 34453886,
  doi:10.1016/j.cub.2021.08.016. Total expenditure plateaus at high activity
  (constrained model). Pontzer 2016, PMID 26832439, doi:10.1016/j.cub.2015.12.046.
- Double counting, as applied here: a PAL multiplies resting energy and already
  contains the energy of the activity it describes. If the device's exercise kcal are
  added on top, the PAL must describe the day without the sport (FAO's +0.20 PAL per
  daily hour shows the size of the overlap). The project counts training energy as
  Garmin `active_kcal`, never `total_kcal`, because the total repeats the resting
  energy of those minutes (CLAUDE.md, "Giving diet advice", rule 3). Garmin's own
  definition of `active_kcal` was not verified in a Garmin primary source: only
  user-forum descriptions (energy above resting rate) were found.

### 3. Protein

- ISSN position stand: 1.4-2.0 g/kg/d sufficient for most exercising people to build
  or maintain muscle; 2.3-3.1 g/kg/d may be needed by **resistance-trained** people in
  energy deficit. Jäger 2017, PMID 28642676, doi:10.1186/s12970-017-0177-8.
- Meta-analysis of 49 RCTs (1,863 people, resistance training ≥6 weeks): no further
  fat-free-mass gain above **1.62 g/kg/d**. Morton 2018, PMID 28698222, doi:10.1136/bjsports-2017-097608.
- 74 RCTs, healthy non-obese adults: extra protein adds lean mass in people doing
  resistance exercise (<65 y at ≥1.6 g/kg/d); outside resistance training the effect
  is unclear. Nunes 2022, PMID 35187864, doi:10.1002/jcsm.12922.
- 105 RCTs, dose-response: +0.39 kg lean mass per +0.1 g/kg/d below 1.3 g/kg/d,
  +0.12 kg above it. Tagawa 2021, PMID 33300582, doi:10.1093/nutrit/nuaa104.
- 24 RCTs of energy-restricted diets (~12 weeks): high vs standard protein, −0.79 kg
  weight, −0.87 kg fat, **+0.43 kg fat-free mass**, smaller fall of resting energy
  (+595 kJ ≈ 142 kcal/d). Wycherley 2012, PMID 23097268, doi:10.3945/ajcn.112.044321.
- Review on weight loss and maintenance: higher-protein diets of **1.2-1.6 g/kg/d**,
  ~25-30 g per meal, improve appetite, weight management and cardiometabolic risk;
  adherence drives the long-term results. Leidy 2015, PMID 25926512,
  doi:10.3945/ajcn.114.084038.

### 4. Deficit size and how long before the measured balance is reliable

- Obesity guideline (Recommendation 3a): 1200-1500 kcal/d for women, or a 500 or
  750 kcal/d deficit (evidence statement also cites a 30% deficit). Jensen 2013
  AHA/ACC/TOS, PMID 24222017, doi:10.1161/01.cir.0000437739.71477.ee. Written for
  overweight and obesity, not for a lean person.
- Athletes with resistance training: intake −19% → 0.7%/wk weight loss, lean mass
  **+2.1%**; intake −30% → 1.0%/wk, lean mass unchanged. Garthe 2011, PMID 21558571,
  doi:10.1123/ijsnem.21.2.97.
- Meta-regression: a deficit of ~500 kcal/d prevented lean-mass gains with resistance
  training; avoid deficits >500 kcal/d to preserve lean mass. Murphy & Koehler 2022,
  PMID 34623696, doi:10.1111/sms.14075.
- Weight responds slowly to an intake change (half-time ~1 year), so the "3500 kcal per
  pound" rule overstates long-term loss. Hall 2011, PMID 21872751,
  doi:10.1016/S0140-6736(11)60812-X.
- Intake estimated from weight: with realistic water swings, **daily weigh-ins over
  >28 days** are needed for a 95% CI under 300 kcal/d. Hall & Chow 2011,
  PMID 21562087, doi:10.3945/ajcn.111.014399. Validated against DLW/DXA over 2 years
  (CALERIE, 140 people): individual RMSD 215 kcal/d. Sanghvi 2015, PMID 26040640,
  doi:10.3945/ajcn.115.111070.
- Early diet weight loss is partly glycogen with 3-4 parts water. Kreitzman 1992,
  PMID 1615908, doi:10.1093/ajcn/56.1.292S.
- Fluid retention (self-reported) peaks on the first day of menstrual flow, lowest
  mid-follicular. White 2011, PMID 21845193, doi:10.1155/2011/138451.
- Underreporting vs DLW: women underreported energy by 16-20% on 24-h recalls and
  34-38% on food-frequency questionnaires. Subar 2003 (OPEN), PMID 12835280,
  doi:10.1093/aje/kwg092. A weighed app diary is a different instrument, but the bias
  is systematic, so more days do not shrink it.
- Not used: the IOC 2023 consensus on Relative Energy Deficiency in Sport (Mountjoy
  2023, PMID 37752011) is relevant to an active woman in deficit, but only its
  abstract was read here, so no energy-availability threshold is quoted.

## Open points for LB-92

- Resting energy as a range (MSJ ± 10%) or a point with a low-side lean.
- The discount on device exercise kcal (e.g. count ~70-75%, from the 28% compensation
  and the device error) or full value with an early correction from `trend`.
- Protein per kg of body weight vs a reference weight when BMI is high.
- Which weeks `trend` trusts first: skip week 1, wait for 4 weeks, and treat the gap
  between the diary balance and the weight-implied balance as a measure of
  underlogging.
