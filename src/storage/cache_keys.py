from math import isfinite


def radius_key(radius_pc):
    """
    Representation unique du rayon, compatible
    avec les anciens caches de rayon entier.
    """

    if (
        isinstance(radius_pc, bool)
        or not isinstance(radius_pc, (int, float))
    ):
        raise ValueError("Rayon invalide")

    try:
        radius = float(radius_pc)
    except OverflowError as error:
        raise ValueError("Rayon invalide") from error

    if not isfinite(radius) or radius <= 0:
        raise ValueError("Rayon invalide")

    if radius.is_integer():
        return str(int(radius))

    return repr(radius)