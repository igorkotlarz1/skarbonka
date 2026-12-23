// A thin React wrapper around ECharts: only the parts the dashboard uses are bundled.
import { BarChart, PieChart } from 'echarts/charts'
import { GridComponent, TooltipComponent } from 'echarts/components'
import * as echarts from 'echarts/core'
import type { EChartsCoreOption } from 'echarts/core'
import { SVGRenderer } from 'echarts/renderers'
import { useEffect, useRef } from 'react'

echarts.use([BarChart, PieChart, GridComponent, TooltipComponent, SVGRenderer])

type Props = {
  option: EChartsCoreOption
  label: string
  height: number
  onPick?: (index: number) => void
}

export function Chart({ option, label, height, onPick }: Props) {
  const element = useRef<HTMLDivElement>(null)
  const chart = useRef<echarts.ECharts>(null)
  const pick = useRef(onPick)

  useEffect(() => {
    pick.current = onPick
  })

  useEffect(() => {
    const instance = echarts.init(element.current, null, { renderer: 'svg' })
    chart.current = instance
    instance.on('click', (event) => pick.current?.(event.dataIndex))
    const resize = new ResizeObserver(() => instance.resize())
    resize.observe(element.current!)
    return () => {
      resize.disconnect()
      instance.dispose()
    }
  }, [])

  useEffect(() => {
    chart.current?.setOption(option, { notMerge: true })
    chart.current?.resize()
  }, [option, height])

  return <div ref={element} role="img" aria-label={label} style={{ height }} />
}
