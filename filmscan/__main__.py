import sys

if __name__ == "__main__":      # indispensable : le worker matériel utilise multiprocessing « spawn »
    from .app import main
    sys.exit(main())
