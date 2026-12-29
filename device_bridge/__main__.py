import sys

if '--self-test' in sys.argv:
    from device_bridge.self_test import main
    raise SystemExit(main())
else:
    from device_bridge.app import main
    main()
