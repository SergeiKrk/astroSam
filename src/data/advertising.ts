export interface AdPlacement {
  page: string
  sourceUrl: string
  url: string
  advertiser: string
}

// Fill only from the verified partner/ORD record for the specific page and material.
export const approvedAds: AdPlacement[] = []

export function findAd(page: string, sourceUrl: string): AdPlacement | undefined {
  const normalized = page.replace(/\/$/, '')
  return approvedAds.find(ad => {
    if (ad.page.replace(/\/$/, '') !== normalized || ad.sourceUrl !== sourceUrl || !ad.advertiser.trim()) return false
    const url = new URL(ad.url)
    return url.protocol === 'https:' && Boolean(url.searchParams.get('erid'))
  })
}
