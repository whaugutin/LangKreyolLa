"""Fixed Haitian Creole messages shown to the user.

Grouped here so a Haitian Creole speaker can review them in one place.
They are NEW texts: to be reviewed before the demo.
"""

# The model's output stayed invalid after one retry.
NOT_UNDERSTOOD = "M pa byen konprann repons ou a. Tanpri, di l yon lòt jan."

# The user said "maybe" / "I don't know".
UNCERTAIN = (
    "Pa gen pwoblèm. Lè ou konnen repons lan, di m li. "
    "Si kesyon an pa obligatwa, ou ka kite l vid."
)

# Empty answer.
EMPTY_ANSWER = "Mwen pa resevwa okenn repons. Tanpri, reponn kesyon an."

# The field must never be filled by the assistant (password, payment, ...).
FILL_YOURSELF = "Se ou menm ki pou ranpli chan sa a dirèkteman nan fòmilè a."

# Explanation fallback: the model gave no usable explanation.
EXPLANATION_UNAVAILABLE = "M pa rive esplike kesyon sa a. Men sa fòmilè a di:"

# The field has no visible question or label.
NO_QUESTION = "Fòmilè a pa bay okenn kesyon pou chan sa a."

# Appended to the explanation of a required field.
REQUIRED_SUFFIX = "(Kesyon sa a obligatwa.)"
