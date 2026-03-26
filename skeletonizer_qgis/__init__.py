def classFactory(iface):
    from .plugin import SkeletonizerPlugin

    return SkeletonizerPlugin(iface)
