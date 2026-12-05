import { useEffect, useState } from 'react'
import { api } from '../../lib/api'
import type { GroupRecommendationsData } from '../../types'
import { GroupDialog } from './GroupDialog'
import '../css/GroupRecommendations.css'

interface GroupRecommendationsProps {
  groupId: number
  memberCount: number
  onClose: () => void
}

interface RecommendationGameData {
  id: number
  name: string
  cover_url: string
  platforms: string[]
}

interface Recommendation {
  game: RecommendationGameData
  ratingTotal: number
  usersRated: number
}

const numberFormatter = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 })

function combineRecommendations(data: GroupRecommendationsData): Recommendation[] {
  /*
  Collapses different modes of a game into one value and combines their platforms. 
  */
  const games = new Map<number, Recommendation>() // Dictionary mapping of games to their recommendation
  data.game_modes.forEach((gameMode, index) => {
    const this_game_rec = games.get(gameMode.id)
    //If the game was already added to the mapping, append the (unique) platforms of this mode to its list of platforms
    if (this_game_rec) {
      this_game_rec.game.platforms = [...new Set([...this_game_rec.game.platforms, ...gameMode.platforms])]
    } 
    //If the game was not already added, create a new mapping in the dictionary for it
    else {
      games.set(gameMode.id, {
        game: {
          id: gameMode.id,
          name: gameMode.name,
          cover_url: gameMode.cover_url,
          platforms: [...new Set(gameMode.platforms)],
        },
        ratingTotal: data.ratings[index],
        usersRated: data.users_rated[index],
      })
    }
  })
  //Return the recommendations
  return [...games.values()]
}

function RecommendationCard({ recommendation, memberCount }: { recommendation: Recommendation, memberCount: number }) {
  /*
  The card that shows the recommendation info when it is available.
  */
  const { game, ratingTotal, usersRated } = recommendation
  const [coverFailed, setCoverFailed] = useState(false)
  const averageRating = usersRated > 0 ? ratingTotal / usersRated  : null
  const overallScore = averageRating === null ? 0 : averageRating / 10 // Use the average until a separate recommendation score is available.
  const playedPercentage = memberCount > 0 ? usersRated / memberCount * 100 : 0
  const ratingLabel = averageRating === null ? '—' : numberFormatter.format(averageRating)

  return (
    <article className="group-recommendation-card" aria-label={game.name}>
      <div className="group-recommendation-game">
        {game.cover_url && !coverFailed ? (
          <img
            className="group-recommendation-cover"
            src={game.cover_url}
            alt={`${game.name} cover`}
            onError={() => setCoverFailed(true)}
          />
        ) : (
          <div className="group-recommendation-cover group-recommendation-cover-placeholder">No cover available</div>
        )}
        <h3>{game.name}</h3>
        {game.platforms.length > 0 ? (
          <ul className="group-recommendation-platforms" aria-label="Platforms">
            {game.platforms.map(platform => <li key={platform}>{platform}</li>)}
          </ul>
        ) : <p className="group-recommendation-no-platforms">Platforms unavailable</p>}
      </div>

      <dl className="group-recommendation-metrics">
        <div className="group-recommendation-metric">
          <dt>Average rating</dt>
          <dd>{ratingLabel}<span className="group-recommendation-scale">/100</span></dd>
        </div>
        <div className="group-recommendation-metric">
          <dt>of members played it</dt>
          <dd>{numberFormatter.format(playedPercentage)}<span className="group-recommendation-scale">%</span></dd>
        </div>
        <div className="group-recommendation-metric group-recommendation-overall">
          <dt>Overall score</dt>
          <dd>{overallScore === null ? '—' : numberFormatter.format(overallScore)}<span className="group-recommendation-scale">/10</span></dd>
        </div>
      </dl>
    </article>
  )
}

export function GroupRecommendations({ groupId, memberCount, onClose }: GroupRecommendationsProps) {
  /*
  The parent component of the recommendation card; displays it if there are recommendations available for the group, and displays 
  appropriate alternate message if not.
  */
  const [recommendations, setRecommendations] = useState<Recommendation[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [retryAttempt, setRetryAttempt] = useState(0)

  useEffect(() => {
    let active = true
    setLoading(true)
    setError(null)
    setRecommendations([])

    async function loadRecommendations() {
      try {
        const data = await api.get<GroupRecommendationsData>(`/get_recs/${groupId}`)
        if (active) setRecommendations(combineRecommendations(data))
      } catch (err) {
        if (!active) return
        setError(err instanceof Error && /^API (403|404):/.test(err.message)
          ? 'This group is unavailable or you’re no longer a member.'
          : 'We couldn’t load recommendations. Please try again.')
      } finally {
        if (active) setLoading(false)
      }
    }

    loadRecommendations()
    return () => { active = false }
  }, [groupId, retryAttempt])

  return (
    <GroupDialog title="Group recommendations" className="group-recommendations-dialog" onClose={onClose}>
      {loading ? (
        <p className="group-recommendations-state" role="status">Finding a game for your group…</p>
      ) : error ? (
        <div className="group-recommendations-state">
          <p className="group-dialog-error" role="alert">{error}</p>
          <button className="group-dialog-button" onClick={() => setRetryAttempt(value => value + 1)}>Try again</button>
        </div>
      ) : recommendations.length === 0 ? (
        <div className="group-recommendations-state" role="status">
          <p className="group-recommendations-empty-title">No recommendations yet</p>
          <p>Have members rate games and set their platforms and play modes for this group, then try again.</p>
          <button className="group-dialog-button" onClick={() => setRetryAttempt(value => value + 1)}>Try again</button>
        </div>
      ) : (
        <div className="group-recommendations-results">
          {recommendations.map(recommendation => (
            <RecommendationCard key={recommendation.game.id} recommendation={recommendation} memberCount={memberCount} />
          ))}
        </div>
      )}
    </GroupDialog>
  )
}
