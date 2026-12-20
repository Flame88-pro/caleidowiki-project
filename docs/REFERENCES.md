# References

Tools, papers, datasets and services related to CaleidoWiki. How they shaped the method is discussed in the [design document](DESIGN.md) (section "Related work").

## Tools for comparing language versions

- **Manypedia: Comparing Language Points of View of Wikipedia Communities.** P. Massa, F. Scrinzi. WikiSym 2012; extended version in First Monday 18(1), 2013. [Paper](https://opensym.cs.fau.de/ws2012/p13wikisym2012.pdf) · [code](https://github.com/volpino/Manypedia) (AGPL-3.0).
  Shows two language versions side by side with machine translation and editor statistics, and introduces the notion of a Linguistic Point of View; the service is no longer online.

- **Omnipedia: Bridging the Wikipedia Language Gap.** P. Bao, B. Hecht, S. Carton, M. Quaderi, M. Horn, D. Gergle. CHI 2012. [Paper](https://brenthecht.com/papers/bhecht_CHI2012_omnipedia.pdf).
  Compares 25 language editions at once through aligned outgoing links and shows which topics are shared and which are unique to one edition; it deliberately avoids aligning text.

- **Locating Information Gaps and Narrative Inconsistencies Across Languages: A Case Study of LGBT People Portrayals on Wikipedia (InfoGap).** F. Samir, C. Y. Park, A. Field, V. Shwartz, Y. Tsvetkov. EMNLP 2024. [arXiv:2410.04282](https://arxiv.org/abs/2410.04282) · [ACL Anthology](https://aclanthology.org/2024.emnlp-main.384/) · [code](https://github.com/smfsamir/infogap).
  The reference method for aligning facts across languages: decomposition into facts, retrieval of candidates with multilingual embeddings and hubness correction, then local verification by a language model, evaluated with human annotation in both directions.

- **WikiGap: Promoting Epistemic Equity by Surfacing Knowledge Gaps Between English Wikipedia and other Language Editions.** Z. Wang, Y. Zhang, D. Yoon, N. Vincent, F. Samir, V. Shwartz. arXiv 2025; CSCW 2026. [arXiv:2505.24195](https://arxiv.org/abs/2505.24195).
  An interface built on InfoGap that shows facts from other editions inside English Wikipedia, with provenance cards and links to the original sentence; a user study with 21 participants.

- **MultiWiki: Interlingual Text Passage Alignment in Wikipedia.** S. Gottschalk, E. Demidova. ACM Transactions on the Web 11(1), 2017. [arXiv:1905.08675](https://arxiv.org/abs/1905.08675).
  Aligns passages between two language versions using translated terms, normalised temporal expressions and entities, with annotated benchmarks.

- **Analysing Temporal Evolution of Interlingual Wikipedia Article Pairs.** S. Gottschalk, E. Demidova. SIGIR 2016 (demo). [arXiv:1702.00716](https://arxiv.org/abs/1702.00716).
  A timeline of the similarity between two language versions over time, with side-by-side comparison at a chosen date: the closest precedent combining the language and time axes.

## Tools for page history and authorship

- **WikiBlame.** Flominator. [Tool](https://wikiblame.toolforge.org/wikiblame.php) · [documentation](https://en.wikipedia.org/wiki/Wikipedia:WikiBlame) · [code](https://github.com/FlominatorTM/wikiblame) (GPL-3.0).
  Finds the revision that added or removed a given string, by linear or binary search through the history.

- **XTools.** Wikimedia Community Tech and contributors. [Documentation](https://www.mediawiki.org/wiki/XTools) · [API](https://xtools.wmcloud.org/api) · [code](https://github.com/wikimedia/xtools) (GPL-3.0).
  Page statistics, top editors, blame and authorship through a REST API; useful context for an article's history.

- **WikiWho and Who Wrote That?** F. Flöck, M. Acosta; maintained by Wikimedia Community Tech and Wiki Education. [Documentation](https://www.mediawiki.org/wiki/WikiWho) · [API](https://wikiwho-api.wmcloud.org/) · [Who Wrote That?](https://www.mediawiki.org/wiki/Who_Wrote_That%3F) · [algorithm code](https://github.com/wikiwho/WikiWho) (MIT) · [API code](https://github.com/wikimedia/wikiwho_api) (GPL-3.0).
  Token-level attribution over the full history, including which revisions removed and reinserted each token, for about 70 languages.

- **WikiWho: precise and efficient attribution of authorship of revisioned content.** F. Flöck, M. Acosta. WWW 2014. [DOI 10.1145/2566486.2568026](https://dl.acm.org/doi/10.1145/2566486.2568026).
  The paper describing the WikiWho algorithm and its evaluation.

- **Research:Content persistence.** Wikimedia Research. [Page](https://meta.wikimedia.org/wiki/Research:Content_persistence).
  Overview of methods that track how long content survives in an article.

## Research on differences between language editions

- **The Tower of Babel Meets Web 2.0: User-Generated Content and Its Applications in a Multilingual Context.** B. Hecht, D. Gergle. CHI 2010. [Paper](https://www.brenthecht.com/publications/bhecht_chi2010_towerofbabel.pdf).
  Shows that most concepts exist in a single language edition and that shared articles describe them differently, against the assumptions of a global consensus and of English as a superset.

- **Growing Wikipedia Across Languages via Recommendation.** E. Wulczyn, R. West, L. Zia, J. Leskovec. WWW 2016. [arXiv:1604.03235](https://arxiv.org/abs/1604.03235).
  Finds articles missing in one language and recommends them to editors; gaps at the level of whole articles rather than facts.

- **Cross-lingual Biography Enrichment via Claim Extraction and Alignment (CLAW-4L).** Y. Song, Z. Chen, E. Sayilov, C. Gardent. EMNLP 2026. [Paper](https://aclanthology.org/2026.emnlp-main.441.pdf) · [code](https://github.com/MeloS7/cross_lingual_biography_enrichment).
  Six relations between pairs of claims (equal, more specific in either direction, complementary, contradiction, unrelated) with a benchmark; the basis of CaleidoWiki's pair judgement.

- **Convergence in Science, Divergence in Religion: Calibrated Framing Differences Across Wikipedia's Language Editions.** H.-H. Chen. arXiv 2026. [arXiv:2608.21821](https://arxiv.org/abs/2608.21821) · [code](https://github.com/hhchen1105/cross-linqual-concept).
  Measures differences of framing between editions with embeddings calibrated per language pair; similarity thresholds mean different things for different pairs.

## Wikimedia datasets and services

- **Cross-lingual Section Alignment (at Large Scale).** M. Aslam, D. Sáez-Trumper, Wikimedia Research, 2022. [Project page](https://meta.wikimedia.org/wiki/Research:Expanding_Wikipedia_articles_across_languages/Inter_language_approach/Section_Alignment_at_Large_Scale) · [dataset](https://analytics.wikimedia.org/published/datasets/one-off/section_alignment/) · [code](https://gitlab.wikimedia.org/mnz/section-alignment).
  Alignments of section titles for 205 languages, published as SQLite files; CaleidoWiki uses them for section alignment.

- **Fair multilingual vandalism detection system for Wikipedia (Revert Risk).** M. Trokhymovych, M. Aslam, A.-J. Chou, R. Baeza-Yates, D. Sáez-Trumper. KDD 2023. [arXiv:2306.01650](https://arxiv.org/abs/2306.01650) · [model card](https://meta.wikimedia.org/wiki/Machine_learning_models/Production/Language-agnostic_revert_risk).
  Predicts the probability that an edit will be reverted; trained on reverts, so subtle changes that are never reverted are outside what it learns.

- **ORES: Lowering Barriers with Participatory Machine Learning in Wikipedia.** A. Halfaker, R. S. Geiger. CSCW 2020. [arXiv:1909.05189](https://arxiv.org/abs/1909.05189).
  The earlier Wikimedia service for scoring edit quality, now being replaced by Revert Risk.

- **Research:Wikipedia Edit Types and mwedittypes.** I. Johnson, J. Amamgbu, Wikimedia Research. [Project page](https://meta.wikimedia.org/wiki/Research:Wikipedia_Edit_Types) · [code](https://github.com/geohci/edit-types) (MIT).
  A structured diff of wikitext that counts inserted, removed, changed and moved references, links, templates, tables and sentences.

- **Wikidiff2 and API:Compare.** MediaWiki. [Wikidiff2](https://www.mediawiki.org/wiki/Wikidiff2) · [API:Compare](https://www.mediawiki.org/wiki/API:Compare).
  The line and paragraph diff used by MediaWiki, with detection of moved paragraphs; the diff that editors already know.
