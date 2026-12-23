import {connectDesktop} from '../../bridge/src/desktop.mjs'
import {startWorkbench} from './ui.js'

startWorkbench(callbacks=>connectDesktop(window,callbacks))
