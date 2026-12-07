# Méthodes statistiques

Ce document explique, pour chaque statistique affichée dans l'application :
la formule, comment la lire, les hypothèses dont elle dépend et ses limites.
Tous les calculs sont faits par le code Python (`api/stats/`), jamais par l'IA.
Les notes sont toujours ramenées sur 20 : `note/20 = points obtenus / points possibles × 20`.

Repère général : avec 30 élèves par classe, les écarts doivent être assez nets
pour être détectés. Un résultat « non significatif » veut souvent dire
« pas assez de données pour conclure », pas « aucune différence ».

---

## 1. Statistiques descriptives (page *Vue d'ensemble*)

**Moyenne** : `x̄ = Σx / n`. Sensible aux notes extrêmes.

**Médiane** : la note du milieu quand on range les copies. Une moitié des
élèves est au-dessus, l'autre en dessous. Plus robuste que la moyenne.

**Écart-type** : `s = √( Σ(x − x̄)² / (n − 1) )`, l'écart typique à la moyenne.
Un écart-type de 4 sur une moyenne de 12 veut dire que la plupart des notes
sont entre 8 et 16 environ.

**Résumé en cinq nombres et boîtes à moustaches** : minimum, Q1, médiane, Q3,
maximum. Les quartiles sont calculés par interpolation linéaire (comme
`QUARTILE.INC` dans Excel). La boîte contient la moitié centrale des élèves.

**Histogramme** : nombre de copies par tranche de note.

**Part des copies sous 10/20** : simple pourcentage.

**Notes atypiques (score z)** : `z = (x − x̄) / s`, calculé dans la classe et
pour le quiz. |z| ≥ 2 est marqué « atypique » et |z| ≥ 3 « très atypique ».
*Limite* : avec 30 élèves, on s'attend à environ 1 ou 2 |z| ≥ 2 par pur hasard.
C'est un signal à regarder, pas un diagnostic.


### Distributions (page *Distributions*)

- **Histogramme** : une barre par point ([0 ; 1[, …, [19 ; 20]).
- **Densité lissée** : estimateur à noyau gaussien (largeur de Silverman),
  « réfléchi » en 0 et en 20 pour ne pas faire sortir de masse de [0 ; 20] ;
  exprimée en élèves par point, comme les barres. Avec moins de 5 notes, pas
  de courbe.
- **Loi normale de référence** : même moyenne et même écart-type que les
  notes, pour comparer la forme (en tirets).
- **Asymétrie** (coefficient g1 corrigé du biais) : < 0 quand une queue de
  notes basses tire la moyenne vers le bas (cas fréquent d'un quiz facile) ;
  au-delà de ±0,5 on la signale. **Aplatissement** (excès de kurtosis g2) : 0
  pour une loi normale, > 0 pic marqué et valeurs extrêmes, < 0 notes étalées.
- **Shapiro–Wilk** : voir section 3 ; avec des notes entières bornées à 20 la
  normalité est souvent rejetée, ce qui justifie les tests non paramétriques.
- **Mentions** : < 8, 8–10, 10–12, 12–14, 14–16, ≥ 16 (parts en %).
- **Au fil du trimestre** : une boîte par quiz (Q1–Q3, médiane, moyenne en
  pointillés, moustaches du minimum au maximum).
- **Moyennes des élèves** : moyenne de chaque élève sur les quiz originaux
  qu'il a passés (absences ignorées, rattrapages exclus).

### Carnet de notes (page *Élèves et notes*)

- **Rang** : dans la classe, par la moyenne des quiz originaux (1 = la
  meilleure). **Percentile** : part de la classe sous l'élève, plus la moitié
  des ex æquo (50 = milieu de la classe).
- **Tendance** : pente de la droite des moindres carrés des notes de l'élève
  en fonction du numéro du quiz (points par quiz), à partir de 3 quiz ; flèche
  au-delà de ±0,25 point par quiz. Avec 8 quiz bruités, c'est une indication,
  pas un test.
- **Fiche élève** : pour chaque quiz, la note face à la moyenne, la médiane,
  Q1–Q3 et min–max de sa classe, le percentile et le score z ; par thème, le
  pourcentage de points obtenus face à la moyenne de la classe.
- Les noms ne servent qu'à l'affichage ; aucune route IA ne les reçoit.

---

## 2. Analyse des questions (page *Questions*)

**Indice de difficulté p** : `p = moyenne des points sur la question / barème`.
Il va de 0 à 1. *Attention* : un p élevé veut dire une question **facile**.

**Indice de discrimination D** : on classe les élèves selon leur total **sur les
autres questions**, puis `D = (moyenne du groupe fort − moyenne du groupe faible) / barème`,
avec les 27 % les meilleurs et les 27 % les plus faibles (groupes de Kelley).
D < 0,2 est signalé : la question ne sépare pas les élèves qui maîtrisent de
ceux qui ne maîtrisent pas. Une question ratée par tous, réussie par tous,
ambiguë ou mal corrigée a souvent un D faible.
*Pourquoi les « autres » questions* : avec 5 ou 6 questions, les points d'une
question pèsent lourd dans le total. Classer par le total complet gonfle
artificiellement D (même une question notée au hasard paraîtrait discriminante).

**Corrélation question / reste du test (r corrigé)** : corrélation de Pearson
entre les points de la question et le total des autres questions. r < 0,2 est
signalé.

**Alpha de Cronbach** : `α = k/(k−1) · (1 − Σ var(question) / var(total))`, avec
k questions. α mesure à quel point les questions « vont dans le même sens » :
un élève qui réussit l'une réussit-il les autres ? Repères usuels : ≥ 0,7
acceptable, ≥ 0,8 bon. *Limites* : α augmente mécaniquement avec le nombre de
questions, donc un quiz de 5 questions a souvent un α modeste. α n'est calculé
que sur les copies complètes. Un α élevé ne prouve pas que le quiz mesure
une seule compétence.

**α sans la question** : α recalculé en retirant la question. S'il augmente,
la question réduit la cohérence du quiz.

**Réussite par thème** : pour chaque élève, la part des points obtenus sur le
thème (tous les quiz originaux), puis la moyenne sur les élèves. L'intervalle
de confiance à 95 % vaut `moyenne ± t(0,975 ; n−1) · s / √n` (les élèves sont
les unités indépendantes).

---

## 3. Tests statistiques (page *Comparaisons*)

Chaque test affiche : la statistique, la p-valeur, une taille d'effet et un
intervalle de confiance à 95 %. Seuil de signification : 5 %.

**Lire une p-valeur** : c'est la probabilité d'observer un écart au moins aussi
grand **si en réalité il n'y avait aucune différence**. p < 0,05 veut dire
que l'écart est peu compatible avec le hasard seul. Cela ne dit rien de
l'**importance** de l'écart : pour cela, il faut regarder la taille d'effet
et l'intervalle de confiance.

**Vérification de la normalité (Shapiro–Wilk)** : les tests t et l'ANOVA
supposent des notes à peu près normales (en cloche) dans chaque groupe. Si
Shapiro–Wilk rejette la normalité (p < 0,05), l'application passe
automatiquement au test non paramétrique correspondant et l'indique.
*Limite* : avec 30 élèves, ce test est peu puissant. Une non-normalité modérée
peut passer inaperçue, et le test t y est de toute façon assez robuste.

### Deux classes : test t de Welch (ou Mann–Whitney)
- **Welch** : `t = (x̄₁ − x̄₂) / √(s₁²/n₁ + s₂²/n₂)`. Il n'exige pas que les deux
  classes aient la même dispersion. Il donne l'IC de la différence des moyennes.
- **Taille d'effet, d de Cohen** : `d = (x̄₁ − x̄₂) / s_commun`, l'écart en
  « nombre d'écarts-types ». Repères : 0,2 petit, 0,5 moyen, 0,8 grand.
  L'IC de d est approché : `d ± 1,96 · √((n₁+n₂)/(n₁n₂) + d²/(2(n₁+n₂)))`.
- **Repli, Mann–Whitney** : compare les rangs plutôt que les notes. Taille
  d'effet : corrélation bisériale de rang `r = 2U/(n₁n₂) − 1`, soit
  P(un élève de A > un élève de B) − P(l'inverse). Écart estimé par le décalage
  de Hodges–Lehmann (médiane de toutes les différences deux à deux), avec un IC
  par bootstrap (2 000 rééchantillonnages).

### Trois classes ou plus : ANOVA + Tukey (ou Kruskal–Wallis)
- **ANOVA à un facteur** : `F = variance entre classes / variance dans les classes`.
  Taille d'effet **η² = SC_entre / SC_totale**, la part de la variance des
  notes expliquée par la classe, avec un IC par bootstrap.
- **Tukey HSD** (`scipy.stats.tukey_hsd`) compare ensuite chaque paire de
  classes en contrôlant le risque d'erreur global. Il donne l'IC de chaque écart.
- **Égalité des variances (Levene, version médiane)** : si elle est rejetée,
  un avertissement est affiché.
- **Repli, Kruskal–Wallis**, puis Mann–Whitney par paire avec correction de
  Holm. Taille d'effet **ε² = H / (n − 1)**.
- L'« intervalle de confiance » du test global est celui du plus grand écart
  entre deux classes.

### Thème × classe : test du khi-deux d'indépendance
- On compte une **erreur** quand l'élève obtient moins de 50 % des points d'une
  question. Le tableau croise classes et thèmes (nombre d'erreurs).
- `χ² = Σ (observé − attendu)² / attendu`. Hypothèse nulle : les erreurs de
  chaque classe se répartissent entre les thèmes dans les mêmes proportions.
- **V de Cramér** = `√(χ² / (n · (min(lignes, colonnes) − 1)))`, entre 0 et 1.
- **Résidus ajustés** (carte divergente) : les cases dont |résidu| > 2 s'écartent
  nettement de l'indépendance (bleu : moins d'erreurs que prévu, rouge : plus).
- *Hypothèses et limites* : le khi-deux suppose des observations indépendantes.
  Or les réponses d'un même élève sont liées, donc la p-valeur est trop
  optimiste. C'est pourquoi l'IC de V est calculé par **bootstrap par élève**
  (on tire des élèves au hasard, avec toutes leurs réponses). Les effectifs
  attendus doivent être ≥ 5 ; c'est vérifié et affiché. Le seuil de 50 % est
  une convention.

### Original et rattrapage : test t apparié (ou Wilcoxon)
- On compare **les mêmes élèves** : différence `dᵢ = rattrapage − original`.
  `t = d̄ / (s_d / √n)`. Taille d'effet **d_z = d̄ / s_d**. L'IC porte sur la
  différence moyenne.
- **Repli, Wilcoxon (rangs signés)** si les différences ne sont pas normales.
  Taille d'effet : corrélation bisériale de rang appariée. Estimation : la
  pseudo-médiane de Hodges–Lehmann, avec un IC par bootstrap.
- **Régression vers la moyenne (avertissement toujours affiché)** : le
  rattrapage est passé surtout par les élèves qui ont eu une mauvaise note.
  Une partie de leur mauvaise note était de la malchance (forme du jour,
  questions moins favorables). Ils remonteraient donc un peu même sans rien
  apprendre. Une hausse ne prouve pas à elle seule l'efficacité de la remédiation.
- *Autre limite* : si le rattrapage est plus difficile ou plus facile que
  l'original, la différence mélange progrès et difficulté. Le modèle de Rasch
  (section 5) sépare les deux.

---

## 4. Évolution (page *Évolution*)

Seuls les quiz originaux sont utilisés (les rattrapages ne concernent qu'une
partie des élèves). La semaine est comptée à partir du premier quiz.

**Tendance d'une classe** : régression linéaire par moindres carrés de la
moyenne de la classe en fonction de la semaine : `moyenne = a + b · semaine`.
- `b` est la progression en points par semaine. Son IC à 95 % vaut
  `b ± t(0,975 ; n−2) · ES(b)`. On parle de « progression » seulement si l'IC
  ne contient pas 0.
- *Limites* : il n'y a que 8 points (un par quiz), donc l'IC est large. Les quiz
  portent sur des thèmes différents de difficulté différente : une « baisse »
  peut venir d'un chapitre plus dur, pas d'une baisse de niveau. Une droite
  résume mal une évolution non linéaire.

**Trajectoires individuelles** : la note de chaque élève à chaque quiz.

**Élèves à risque** : note sous 10/20 aux **deux derniers** quiz passés
(absences ignorées). Un élève qui a eu deux notes consécutives sous 10 plus tôt
dans le trimestre, mais plus maintenant, est marqué « a été en difficulté ».
C'est une règle simple et transparente, pas une prédiction.

**Corrélations entre quiz** : corrélation de Pearson entre les notes de deux
quiz, sur les élèves qui ont passé les deux (au moins 5). Proche de 1 : les deux
quiz classent les élèves de la même façon.

**Prévoir la fin du trimestre** : régression linéaire multiple. La cible est
la **moyenne des quiz de la seconde moitié du trimestre**, faute de moyenne
trimestrielle dans la base. Les variables explicatives sont les notes de
chacun des premiers quiz.
- Coefficients `β = (XᵀX)⁻¹Xᵀy`, avec erreurs-types, IC et p-valeurs (test t).
- **R²** : part de la variance expliquée. **R² ajusté** : corrigé du nombre de
  variables.
- **Erreur de prévision en validation croisée** (un élève laissé de côté à la
  fois, calculée exactement par la matrice chapeau) : l'erreur typique
  attendue pour un **nouvel** élève. Elle est plus honnête que le R², qui
  flatte le modèle sur les données qui ont servi à l'ajuster.
- *Limites* : les quiz sont fortement corrélés entre eux (colinéarité). Un
  coefficient isolé non significatif ne veut pas dire que le quiz est inutile.
  Les élèves auxquels il manque un quiz sont exclus.

---

## 5. Modèle de Rasch (page *Modèle de Rasch*)

### Le modèle
Le **modèle à crédit partiel** (Partial Credit Model, Masters 1982) place
élèves et questions sur **une même échelle** (le logit). Chaque élève n a une
capacité θₙ. Une question notée de 0 à m points comporte m « marches »
(passer de 0 à 1 point, de 1 à 2, etc.) de difficultés δ₁ … δₘ :

```
P(note = x) = exp( Σ_{k≤x} (θ − δ_k) ) / Σ_{j=0..m} exp( Σ_{k≤j} (θ − δ_k) )
```

Quand θ = δ_k, l'élève a autant de chances d'être juste avant ou juste après la
marche k. La **difficulté b** d'une question est la moyenne de ses marches.
Pour un quiz noté de façon nouvelle, les notes observées sont recodées en
catégories consécutives (par exemple 0 ; 0,5 ; 1,5 → 0, 1, 2).

**Pourquoi le regrouper sur toutes les classes et tous les quiz** : 30 élèves
par classe, c'est trop peu pour estimer une question de façon fiable. Les mêmes
élèves passent plusieurs quiz, ce qui relie toutes les questions sur une
échelle commune.

### L'estimation (maximum de vraisemblance joint, JML)
On cherche les θ et les δ qui rendent les réponses observées les plus
probables. La vraisemblance est maximisée avec `scipy.optimize.minimize`
(L-BFGS-B), avec le gradient exact (« observé − attendu », car le modèle est
de la famille exponentielle). L'échelle n'a pas d'origine naturelle, donc on
impose une marche moyenne nulle. Le code (`api/stats/rasch.py`) commente
chaque étape.

- **Erreurs-types** : `ES = 1/√information` (information de Fisher de chaque
  paramètre). Les IC des tableaux valent `estimation ± 1,96 · ES`.
- **Scores extrêmes** : un élève à 0 partout ou au maximum partout a une capacité
  infinie. Il est mis de côté (et listé), de même pour une question réussie ou
  ratée par tous. On répète jusqu'à ce qu'il n'en reste plus.
- **Fiabilité des élèves** : `(var(θ) − moyenne(ES²)) / var(θ)`, la part de la
  dispersion des θ qui n'est pas du bruit de mesure.

### L'ajustement des questions (infit, outfit)
Avec `E` la note attendue par le modèle et `W` sa variance :
`outfit = moyenne( (x − E)² / W )` et `infit = Σ(x − E)² / ΣW`.
Les deux valent 1 si les réponses suivent le modèle.
- **> 1,3** : plus de bruit que prévu (question ambiguë, notée au hasard, ou qui
  mesure autre chose). C'est le cas de la question piégée des données de
  démonstration (Quiz 5, Q3).
- **< 0,7** : réponses plus prévisibles que prévu (souvent redondance avec
  d'autres questions). C'est moins grave.

### Carte de Wright
À gauche, l'histogramme des capacités des élèves ; à droite, les questions
placées selon leur difficulté, sur le même axe. Une question en face de
nombreux élèves est informative pour eux. Une question bien au-dessus de tous
les élèves ne l'est pour personne.

### Le rattrapage est-il équivalent à l'original ?
- **Écart** = difficulté moyenne des questions du rattrapage − celle de
  l'original, avec son erreur-type.
- **Test d'équivalence (TOST)** : on conclut « équivalent » si l'IC à **90 %**
  de l'écart reste dans **± 0,5 logit**. C'est une marge conventionnelle,
  choisie ici : environ 2 points sur 20 pour un élève moyen. On conclut
  « plus difficile » ou « plus facile » si l'IC à 95 % exclut 0. Sinon, le
  résultat est « indéterminé » (pas assez de données).
- **Courbes caractéristiques** : la note attendue sur 20 aux deux épreuves en
  fonction de θ, et la note attendue pour un élève de niveau moyen parmi ceux
  qui ont passé le rattrapage.
- **Question par question** : chaque question du rattrapage est comparée à la
  question de même rang de l'original (écart b_rattrapage − b_original,
  erreur-type √(se₁² + se₂²), IC à 95 %). Une question est signalée « plus
  difficile » ou « plus facile » si l'écart dépasse **0,5 logit** et que son
  IC à 95 % exclut 0. Chaque question n'est estimée qu'avec une classe ou deux :
  un grand écart seul est souvent du bruit, d'où la double condition. C'est
  ainsi que la page *Questions similaires* contrôle ses variantes une fois les
  notes importées.

### Quiz avec une seule note globale (import « une colonne par quiz »)
Un quiz importé depuis un carnet de notes n'a qu'une note, par exemple sur 20
avec des demi-points : une quarantaine de valeurs possibles. Une étape par
valeur donnerait des dizaines d'étapes estimées chacune sur quelques copies.
Ces notes sont donc regroupées en **5 niveaux** (0, ¼, ½, ¾ et la totalité du
barème, à l'arrondi le plus proche : 0, 5, 10, 15 et 20 pour une note sur 20)
avant l'estimation. On perd un peu d'information, mais les étapes restent
estimables. Avec une seule note par quiz, la page *Questions* (p, D, alpha)
n'a pas de sens et le signale.

### Limites
- **JML** est connu pour exagérer légèrement l'écart entre les difficultés
  lorsque chaque élève répond à peu de questions. Avec environ 50 questions
  par élève, ce biais est faible ici. Une estimation par maximum de
  vraisemblance marginal (MML) l'éviterait, au prix d'un code plus long.
- Les erreurs-types sont des erreurs-types « de modèle » : elles traitent les
  autres paramètres comme connus et sont un peu trop optimistes.
- **Le modèle suppose une capacité constante.** Or les élèves apprennent au
  cours du trimestre, et le rattrapage a lieu après l'original. Si les élèves
  ont progressé entre les deux, le rattrapage paraîtra plus facile qu'il ne
  l'est. Les comparaisons sur un trimestre sont donc approximatives.
- **Test de récupération des paramètres** (`tests/test_rasch.py`) : on simule
  500 élèves et 20 questions à partir de paramètres connus, puis on les
  ré-estime. Les difficultés retrouvées ont une corrélation > 0,98 avec les
  vraies, une erreur quadratique moyenne < 0,15 logit, et l'ajustement des
  questions normales reste proche de 1. Le test vérifie aussi qu'une
  question notée au hasard est bien repérée (infit > 1,3). Sur les données de
  démonstration, où le rattrapage 2 a été rendu plus difficile de 0,7 logit,
  le modèle trouve un écart d'environ 0,7.

---

## 6. Rattrapage (page *Rattrapage*)

Les **3 thèmes les moins réussis** (réussite par thème, section 2) sont
choisis par calcul. Pour chacun, on donne les **3 questions les moins
réussies** (p le plus faible) et les **élèves sous 50 % de réussite** sur ce
thème. Le bouton « Préparer un rattrapage » demande seulement à l'IA de
**rédiger** une justification à partir de ces tableaux : la sélection ne change pas.

---

## 7. Rôle de l'IA

L'IA (Claude) intervient uniquement pour :
1. **Lire la disposition d'un fichier** : elle reçoit les en-têtes, les noms
   de feuilles, le nom du fichier et environ 5 lignes où chaque texte
   (donc chaque nom) est remplacé par une étiquette `[TEXTE k]`. Sa proposition
   est vérifiée par le code (`sanitize_mapping`) puis par le professeur.
2. **Transcrire un PDF ou une photo** : l'image entière est envoyée, y compris
   les noms visibles. Le professeur doit le confirmer explicitement.
   Toutes les vérifications sont ensuite faites par le code.
3. **Rédiger** des brouillons (résumé de la semaine, réponse à une question,
   justification d'un rattrapage, explication d'un test) **à partir des
   tableaux déjà calculés**, où les élèves ne sont désignés que par leur code.
   Chaque texte est affiché comme « Brouillon à relire ».

4. **Questions similaires** : lire l'énoncé d'un quiz (vision pour un PDF ou
   une photo, que le professeur confirme être un énoncé vierge) et écrire
   pour chaque question un **modèle paramétré** (section 9). Elle ne donne
   aucune réponse.

L'IA ne calcule aucune statistique et aucune réponse. Si une question ne peut
pas être tranchée avec les tableaux fournis, elle doit le dire.

---

## 8. Données de démonstration (`data/simulate.py`)

Les données sont simulées avec le modèle à crédit partiel lui-même :
- 3 classes de 30 élèves, de niveaux et de rythmes de progression différents
  (12B progresse le plus vite) ;
- une variation « forme du jour » à chaque quiz ;
- 3 élèves en difficulté par classe ;
- des thèmes de difficulté différente, dans l'ordre des chapitres du manuel (la trigonométrie est la plus difficile) ;
- 3 % d'absences ;
- une question volontairement mauvaise (Quiz 5, Q3, notée au hasard) ;
- 2 rattrapages : le premier de même difficulté que l'original, le second plus
  difficile de 0,7 logit. Ils sont passés par les élèves sous 12/20 et par
  15 % de volontaires.

Comme on connaît la vérité, ces données servent aussi à vérifier que les
méthodes retrouvent ce qui a été simulé.

---

## 9. Questions similaires (page *Questions similaires*)

### Le modèle d'une question
Pour chaque question, l'IA écrit un modèle : des **paramètres** (entiers
dans un intervalle, ou liste de valeurs), des **définitions**
(`f = a*x^2 + b*x + c`), des **contraintes** qui gardent le même type de
question et la même difficulté (`a != 0`, `Mod(b, 2*a) == 0` pour un
extremum entier, `is_square(b^2 - 4*a*c)` pour des racines rationnelles…),
ce qu'est une réponse « propre », les **valeurs d'origine**, le texte avec des
emplacements `{{a}}`, `{{f}}`, et pour chaque sous-question le **calcul** à
faire parmi un catalogue fixe : valeur, développement/factorisation,
dérivée, tangente, extremum, équation, inéquation, limite, primitive et
intégrale, suite arithmétique ou géométrique, loi binomiale, système
linéaire, ensemble de définition, fonction réciproque, primitive passant par
un point, aire sous une courbe, cercle (centre et rayon, ou équation),
translation, rotation, symétrie centrale ou axiale (d'un point ou d'une
courbe), intersection de deux courbes. Ces derniers types reprennent les
exercices du manuel de la classe ; chacun a sa vérification indépendante
(domaine testé en des points, réciproque composée avec la fonction, primitive
dérivée et évaluée au point, aire par intégration numérique, centre du cercle
par annulation du gradient, rotation recalculée avec les nombres complexes,
points d'intersection réinjectés). Une sous-question qui ne relève pas du catalogue (justifier,
lire un graphique…) est marquée « réponse à rédiger ».

### Contrôle du modèle
- **Sécurité** : chaque expression est découpée en symboles et comparée à
  une liste blanche (nombres, opérations, noms déclarés, fonctions usuelles)
  avant que SymPy ne la lise ; les exposants > 50, les factorielles > 100 et
  les paramètres > 10 000 sont refusés.
- **Fidélité** : avec ses valeurs d'origine, le modèle doit redonner
  l'énoncé (similarité du texte affichée ; « à vérifier » sous 0,9) et ses
  calculs doivent passer toutes les vérifications ci-dessous. Sinon la
  question n'est pas variée.

### Tirage et vérification d'une variante
Les valeurs sont tirées sous les contraintes (toutes les combinaisons dans
un ordre aléatoire quand il y en a moins de 20 000). Une variante n'est
gardée que si :
1. **toutes les contraintes** sont vraies (calcul exact) ;
2. **SymPy** calcule chaque réponse et la solution détaillée ;
3. une **vérification indépendante**, par une autre méthode, confirme
   chaque réponse : dérivée comparée à une dérivation numérique, solutions
   réinjectées dans l'équation et nombre de racines réelles compté
   exactement (polynômes) ou par changements de signe, inéquation testée en
   300 points, intégrale comparée à une intégration numérique, extremum
   contrôlé par f′ = 0 et les valeurs voisines, suites recalculées terme à
   terme, probabilités recalculées avec scipy, système vérifié par
   substitution ;
4. chaque réponse est **propre** : entier ou fraction de petit dénominateur,
   pas de racine ni de logarithme si le modèle ne les autorise pas, valeur
   absolue bornée ; les probabilités sont arrondies au nombre de décimales
   demandé ;
5. la **structure** est la même que l'original : même méthode (par exemple
   même signe de Δ, même nombre de solutions, mêmes termes présents dans le
   trinôme), même nature d'extremum, et **même nombre d'étapes** de
   résolution ;
6. la **taille des nombres** (plus grand numérateur ou dénominateur des
   données et des réponses) ne dépasse pas max(2 × original, original + 10).
   Une variante dont les nombres sont nettement plus grands ou plus petits
   (rapport > 1,5 et écart ≥ 5) est signalée.

La réponse affichée est toujours celle de SymPy, jamais celle de l'IA.
Quand le professeur modifie le texte d'une variante, la réponse n'est plus
revérifiée et la question est marquée comme telle.

### Après le rattrapage
Les quiz générés enregistrés deviennent des rattrapages prévus (questions et
barème, sans notes), reliés au quiz d'origine de chaque classe. Quand leurs
notes sont importées sous le même titre, chaque question est comparée à la
question d'origine par le modèle de Rasch (section 5, « question par
question »).

### Limites
- Le « nombre d'étapes » est celui de la solution écrite par le programme ;
  c'est une mesure grossière de la difficulté, complétée par la taille des
  nombres puis, une fois les notes connues, par le modèle de Rasch.
- Seuls les types de calcul du catalogue sont vérifiés automatiquement.
- La base ne contient pas les énoncés des quiz : choisir un quiz enregistré
  relie les versions à ce quiz, mais il faut fournir l'énoncé.
- Sur la feuille de quiz, les cases font 11 cm : un énoncé très long peut
  dépasser (à raccourcir à la main). La consigne réduit la hauteur de la
  première rangée de cases pour que tout tienne sur la page.
- Les questions de lecture graphique ou de construction géométrique restent
  « réponse à rédiger ».
- La version PDF passe par l'impression du navigateur (mise en page proche de
  celle du LaTeX) ; le `.tex` téléchargé se compile avec pdflatex (testé).
