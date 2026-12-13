"""One non-blank issue description in, one portal category out."""

import logging
import re

CATEGORIES = ("ACCOUNT", "SOFTWARE", "NETWORK", "AUDIO")

# Insertion order is the positive tie-break order.
KEYWORDS = {
    "NETWORK": ("wi fi", "wifi", "network", "internet", "connection",
                "ethernet", "vpn", "dns", "offline"),
    "ACCOUNT": ("password", "login", "log in", "sign in", "account",
                "credentials", "mfa", "authentication"),
    "AUDIO": ("audio", "sound", "speaker", "speakers", "microphone", "mic",
              "headphone", "headphones", "headset", "mute", "volume"),
    "SOFTWARE": ("software", "application", "app", "crash", "crashes",
                 "install", "update", "freeze", "document"),
}


def _validate(description):
    if not isinstance(description, str) or not description.strip():
        raise ValueError("A non-blank issue description is required.")


def keyword_classify(description):
    _validate(description)
    words = " " + " ".join(re.findall(r"[^\W_]+", description.casefold())) + " "
    scores = {
        category: sum(f" {phrase} " in words for phrase in phrases)
        for category, phrases in KEYWORDS.items()
    }
    best = max(scores, key=scores.get)
    return best if scores[best] else "SOFTWARE"


def ai_classify(model, description):
    """Direct model prediction for evaluation, without a keyword fallback."""
    _validate(description)
    category = str(model.predict([description])[0])
    if category not in CATEGORIES:
        raise ValueError(f"Unexpected classifier category: {category!r}")
    return category


def build_classifier(model_path, *, mode="keyword", logger=None):
    if mode == "keyword":
        return keyword_classify
    if mode != "ai":
        raise ValueError("PORTAL_CLASSIFIER must be 'keyword' or 'ai'.")

    logger = logger or logging.getLogger(__name__)
    try:
        from joblib import load

        model = load(model_path)
        if set(model.classes_) != set(CATEGORIES) or not callable(model.predict):
            raise ValueError("The model does not match the portal categories.")
    except FileNotFoundError:
        logger.warning("Classifier file %s not found; using keywords.", model_path)
        return keyword_classify
    except Exception:
        logger.exception("Could not load the classifier; using keywords.")
        return keyword_classify

    def predict(description):
        _validate(description)
        try:
            return ai_classify(model, description)
        except Exception:
            logger.exception("AI prediction failed; using keywords.")
            return keyword_classify(description)

    return predict
